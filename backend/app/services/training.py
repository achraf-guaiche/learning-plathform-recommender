"""Trains saved configurations in the background, and keeps a record of each training.

A training holds a PostgreSQL lock for as long as its process lives. PostgreSQL releases it when
the process disappears, for any reason, so a training that still says "running" without its lock
was interrupted.
"""

import logging
import platform
import resource
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from datetime import time as day_time
from typing import Any

import numpy as np
import scipy
from botocore.exceptions import BotoCoreError, ClientError
from rq.exceptions import DuplicateJobError, NoSuchJobError
from rq.job import Job, JobStatus
from rq.timeouts import JobTimeoutException
from sqlalchemy import ColumnElement, Engine, and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, aliased, joinedload

from app.config import get_settings
from app.models import AlgorithmConfig, ConfigStatus, ModelRun, RunStatus
from app.queueing import get_redis, get_training_queue
from app.recommenders import artifact, dataset, registry
from app.recommenders.base import Recommender
from app.storage import ensure_bucket, get_s3

logger = logging.getLogger(__name__)

NIGHTLY_AT = day_time(3, tzinfo=UTC)
TIMEOUT = timedelta(hours=2)
MODELS_KEPT = 3
# Models contain traces of the learners they learned from. Those of a configuration that is not
# trained any more would otherwise keep deleted data for ever.
MODEL_MAX_AGE = timedelta(days=30)
# Time for a request to reach the queue after its row is saved.
QUEUE_DELAY = timedelta(minutes=1)
INTERRUPTED = "Interrupted: the training process stopped before the end. Start it again."


class UnknownConfig(Exception):
    pass


# Asking


def _enqueue(run_id: uuid.UUID) -> None:
    # Suppressed: another worker has just queued it.
    with suppress(DuplicateJobError):
        get_training_queue().enqueue(
            "app.jobs.train_model",
            str(run_id),
            # One job per run, found again by maintain().
            job_id=str(run_id),
            unique=True,
            job_timeout=int(TIMEOUT.total_seconds()),
            result_ttl=0,
            failure_ttl=24 * 3600,
        )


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


def _lock_key(run_id: uuid.UUID) -> ColumnElement[int]:
    return func.hashtextextended(f"model-run:{run_id}", 0)


@contextmanager
def alive(engine: Engine, run_id: uuid.UUID) -> Iterator[None]:
    """On a connection of its own, which closes with the process."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(select(func.pg_advisory_lock(_lock_key(run_id))))
        try:
            yield
        finally:
            connection.execute(select(func.pg_advisory_unlock(_lock_key(run_id))))


def _describe(error: Exception) -> str:
    """For the team. Database and storage errors can contain addresses or data: only their type."""
    name = type(error).__name__
    if isinstance(error, JobTimeoutException):
        return f"Stopped: it took more than {TIMEOUT.total_seconds() / 3600:g} hours."
    if isinstance(error, MemoryError):
        return "Not enough memory."
    if isinstance(error, SQLAlchemyError):
        return f"The database refused or did not answer ({name})."
    if isinstance(error, BotoCoreError | ClientError):
        return f"The file storage refused or did not answer ({name})."
    if isinstance(error, registry.UnknownAlgorithm):
        return f"The algorithm {error} does not exist any more."
    return f"{name}: {error}"[:500]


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


def _finish(db: Session, run_id: uuid.UUID, status: RunStatus, **values: Any) -> bool:
    """False when the run was declared interrupted in the meantime."""
    finished = db.scalar(
        update(ModelRun)
        .where(ModelRun.id == run_id, ModelRun.status == RunStatus.RUNNING)
        .values(status=status, finished_at=datetime.now(UTC), **values)
        .returning(ModelRun.id)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    return finished is not None


def execute(db: Session, run_id: uuid.UUID) -> None:
    """Train one queued run. The caller holds `alive(run_id)`."""
    claimed = db.scalar(
        update(ModelRun)
        .where(ModelRun.id == run_id, ModelRun.status == RunStatus.QUEUED)
        .values(status=RunStatus.RUNNING, started_at=datetime.now(UTC))
        .returning(ModelRun.id)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if claimed is None:
        logger.info("training already done or started", extra={"run_id": str(run_id)})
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
        stored = _finish(
            db,
            run_id,
            RunStatus.SUCCEEDED,
            artifact_key=key,
            artifact_bytes=size,
            duration_s=round(time.monotonic() - started, 2),
            memory_mb=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024,
            data=data.summary(),
            versions={
                "python": platform.python_version(),
                "numpy": np.__version__,
                "scipy": scipy.__version__,
            },
        )
        if not stored:
            _delete_file(key)
    except Exception as exc:
        db.rollback()
        if key is not None:
            _delete_file(key)
        _finish(
            db,
            run_id,
            RunStatus.FAILED,
            error=_describe(exc),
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


def _fail_interrupted(db: Session) -> None:
    for run_id in db.scalars(select(ModelRun.id).where(ModelRun.status == RunStatus.RUNNING)).all():
        # Obtained only if the process that held it is gone. Released by the commit.
        gone = db.scalar(select(func.pg_try_advisory_xact_lock(_lock_key(run_id))))
        if gone and _finish(db, run_id, RunStatus.FAILED, error=INTERRUPTED):
            logger.warning("training interrupted", extra={"run_id": str(run_id)})
        db.commit()


def _queue_forgotten(db: Session, now: datetime) -> None:
    """Rows whose job never reached Redis, or was lost with it."""
    waiting = select(ModelRun.id).where(
        ModelRun.status == RunStatus.QUEUED, ModelRun.created_at < now - QUEUE_DELAY
    )
    for run_id in db.scalars(waiting).all():
        try:
            status = Job.fetch(str(run_id), connection=get_redis()).get_status()
        except NoSuchJobError:
            _enqueue(run_id)
            continue
        if status in (JobStatus.FAILED, JobStatus.STOPPED, JobStatus.CANCELED):
            # The worker stopped before the training could begin.
            db.execute(
                update(ModelRun)
                .where(ModelRun.id == run_id, ModelRun.status == RunStatus.QUEUED)
                .values(status=RunStatus.FAILED, finished_at=now, error=INTERRUPTED)
                .execution_options(synchronize_session=False)
            )
    db.commit()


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
    _fail_interrupted(db)
    _queue_forgotten(db, now)
    _queue_nightly(db, now)
