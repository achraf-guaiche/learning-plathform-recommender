"""Trains saved configurations in the background, and keeps a record of each training."""

import logging
import time
import uuid
from datetime import UTC, datetime, timedelta
from datetime import time as day_time
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session, aliased, joinedload

from app.config import get_settings
from app.models import AlgorithmConfig, ConfigStatus, ModelRun, RunStatus
from app.recommenders import artifact, dataset, registry
from app.recommenders.base import Recommender
from app.services import runs
from app.storage import ensure_bucket, get_s3

logger = logging.getLogger(__name__)

NIGHTLY_AT = day_time(3, tzinfo=UTC)
MODELS_KEPT = 3
# Models contain traces of the learners they learned from. Those of a configuration that is not
# trained any more would otherwise keep deleted data for ever.
MODEL_MAX_AGE = timedelta(days=30)


class UnknownConfig(Exception):
    pass


# Asking


def _enqueue(run_id: uuid.UUID) -> None:
    runs.enqueue("app.jobs.train_model", run_id)


def _with_config() -> Any:
    return select(ModelRun).options(joinedload(ModelRun.config))


def request(db: Session, config_id: uuid.UUID) -> ModelRun:
    """Queue a training, or return the one already waiting or running for this configuration."""
    if db.get(AlgorithmConfig, config_id) is None:
        raise UnknownConfig
    created = db.scalar(
        insert(ModelRun)
        .values(config_id=config_id, data_cutoff=datetime.now(UTC))
        .on_conflict_do_nothing()
        .returning(ModelRun.id)
    )
    db.commit()
    if created is not None:
        # If this fails, the row stays and maintain() queues it later.
        _enqueue(created)
        mine = _with_config().where(ModelRun.id == created)
    else:
        # The active one. If it has just finished, it is the latest.
        mine = _with_config().where(ModelRun.config_id == config_id)
        mine = mine.order_by(ModelRun.created_at.desc()).limit(1)
    run: ModelRun = db.scalars(mine).one()
    return run


def list_runs(
    db: Session, config_id: uuid.UUID | None, page: int, page_size: int
) -> tuple[list[ModelRun], int]:
    """Latest first, and the total number."""
    where = [] if config_id is None else [ModelRun.config_id == config_id]
    total = db.scalar(select(func.count()).select_from(ModelRun).where(*where)) or 0
    ordered = _with_config().where(*where).order_by(ModelRun.created_at.desc(), ModelRun.id)
    return list(db.scalars(ordered.limit(page_size).offset((page - 1) * page_size))), total


# Training


def _store(key: str, model: Recommender, sample: list[str]) -> int:
    """Save the model, then prove that the saved one gives the same answers."""
    content = artifact.dump(model)
    ensure_bucket(get_settings().s3_models_bucket)
    get_s3().put_object(Bucket=get_settings().s3_models_bucket, Key=key, Body=content)
    saved = read_model(key)
    for user_id in sample:
        if saved.recommend(user_id, 10) != model.recommend(user_id, 10):
            raise artifact.InvalidArtifact("the saved model gives other answers than the original")
    return len(content)


def read_model(key: str) -> Recommender:
    answer = get_s3().get_object(Bucket=get_settings().s3_models_bucket, Key=key)
    return artifact.load(answer["Body"].read())


def _delete_file(key: str) -> bool:
    try:
        get_s3().delete_object(Bucket=get_settings().s3_models_bucket, Key=key)
    except (BotoCoreError, ClientError) as exc:
        logger.warning("model not deleted", extra={"error": type(exc).__name__})
        return False
    return True


def execute(db: Session, run_id: uuid.UUID) -> None:
    """Train one queued run. The caller holds `runs.alive(run_id)`."""
    if not runs.claim(db, ModelRun, run_id):
        return
    started = time.monotonic()
    key = None
    try:
        run = db.scalars(_with_config().where(ModelRun.id == run_id)).one()
        config, cutoff = run.config, run.data_cutoff
        algorithm = registry.get(config.algorithm)
        params = algorithm.params_model.model_validate(config.params)
        destination = f"{config.algorithm}/{config.id}/{run_id}.npz"
        data = dataset.load(db, cutoff)
        # Training can be long: no transaction stays open meanwhile.
        db.commit()
        model = algorithm()
        model.fit(data, params)
        key = destination
        size = _store(key, model, data.user_ids[:20])
        stored = runs.finish(
            db,
            ModelRun,
            run_id,
            RunStatus.SUCCEEDED,
            artifact_key=key,
            artifact_bytes=size,
            duration_s=round(time.monotonic() - started, 2),
            memory_mb=runs.peak_memory_mb(),
            data=data.summary(),
            versions=runs.versions(),
        )
        if not stored:
            _delete_file(key)
    except Exception as exc:
        db.rollback()
        if key is not None:
            _delete_file(key)
        runs.finish(
            db,
            ModelRun,
            run_id,
            RunStatus.FAILED,
            error=runs.describe(exc),
            duration_s=round(time.monotonic() - started, 2),
        )
        # The worker logs it, and counts a failed job.
        raise
    delete_old_models(db)


def delete_old_models(db: Session) -> int:
    """Keep the latest models of each configuration. The records of the runs stay."""
    rank = func.row_number().over(
        partition_by=ModelRun.config_id,
        order_by=(ModelRun.data_cutoff.desc(), ModelRun.created_at.desc()),
    )
    ranked = (
        select(ModelRun.id, ModelRun.config_id, ModelRun.artifact_key, ModelRun.data_cutoff)
        .add_columns(rank.label("rank"))
        .where(ModelRun.artifact_key.is_not(None))
        .subquery()
    )
    # The latest model of a configuration trained every night is replaced, never too old.
    nightly = select(_nightly_configs().subquery().c.id)
    too_old = (ranked.c.data_cutoff < datetime.now(UTC) - MODEL_MAX_AGE) & or_(
        ranked.c.rank > 1, ranked.c.config_id.not_in(nightly)
    )
    rows = db.execute(
        select(ranked.c.id, ranked.c.artifact_key).where(or_(ranked.c.rank > MODELS_KEPT, too_old))
    ).all()
    # First the file, then the row: if the process stops in between, the next time repeats it.
    deleted = [row.id for row in rows if _delete_file(row.artifact_key)]
    db.execute(
        update(ModelRun)
        .where(ModelRun.id.in_(deleted))
        .values(artifact_key=None)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return len(deleted)


# Every minute or two, in the training worker while it is idle


def _nightly_configs() -> Any:
    """The published one, and for each algorithm the latest version trained at least once."""
    trained = (
        select(ModelRun.id)
        .where(ModelRun.config_id == AlgorithmConfig.id, ModelRun.status == RunStatus.SUCCEEDED)
        .exists()
    )
    names = [algorithm.name for algorithm in registry.all_algorithms()]
    latest = (
        select(AlgorithmConfig.id)
        .where(trained, AlgorithmConfig.algorithm.in_(names))
        .ext(distinct_on(AlgorithmConfig.algorithm))
        .order_by(AlgorithmConfig.algorithm, AlgorithmConfig.version.desc())
        .subquery()
    )
    live = and_(AlgorithmConfig.status == ConfigStatus.LIVE, AlgorithmConfig.algorithm.in_(names))
    return select(AlgorithmConfig.id).where(or_(live, AlgorithmConfig.id.in_(select(latest.c.id))))


def latest_night(now: datetime) -> datetime:
    today = datetime.combine(now.date(), NIGHTLY_AT)
    return today if now >= today else today - timedelta(days=1)


def _queue_nightly(db: Session, now: datetime) -> None:
    """Also after 3:00, if the computer was off or asleep."""
    night = latest_night(now)
    recent = aliased(ModelRun)
    up_to_date = select(recent.config_id).where(
        recent.status == RunStatus.SUCCEEDED, recent.data_cutoff >= night
    )
    due = _nightly_configs().subquery()
    for config_id in db.scalars(select(due.c.id).where(due.c.id.not_in(up_to_date))).all():
        run_id = db.scalar(
            insert(ModelRun)
            .values(config_id=config_id, data_cutoff=night, nightly_for=night.date())
            .on_conflict_do_nothing()
            .returning(ModelRun.id)
        )
        db.commit()
        if run_id is not None:
            _enqueue(run_id)


def maintain(db: Session, now: datetime | None = None) -> None:
    now = now or datetime.now(UTC)
    runs.maintain(db, ModelRun, _enqueue, now)
    _queue_nightly(db, now)
