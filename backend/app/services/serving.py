"""The published model, kept in memory. Read at each request, so publishing needs no restart."""

import logging
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AlgorithmConfig, ConfigStatus, ModelRun
from app.recommenders.base import Recommender
from app.recommenders.options import ListOptions
from app.services import training

logger = logging.getLogger(__name__)

# A request does not wait longer for a model: Popularity answers meanwhile.
WAIT_S = 0.1
# After a failure, storage is left alone for a while.
RETRY_S = 30


class NoModel(Exception):
    """The reason goes in recommendation_logs.problem."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class Live:
    config_id: uuid.UUID
    algorithm: str
    version: int
    options: ListOptions
    run_id: uuid.UUID | None  # null when its model was never trained, or is deleted
    artifact_key: str | None


def live(db: Session) -> Live | None:
    """The published configuration, with its latest model."""
    latest = (
        select(ModelRun.id, ModelRun.config_id, ModelRun.artifact_key)
        .join(AlgorithmConfig, AlgorithmConfig.id == ModelRun.config_id)
        .where(AlgorithmConfig.status == ConfigStatus.LIVE, ModelRun.artifact_key.is_not(None))
        .order_by(ModelRun.data_cutoff.desc(), ModelRun.created_at.desc())
        .limit(1)
        .subquery()
    )
    row = db.execute(
        select(AlgorithmConfig, latest.c.id, latest.c.artifact_key)
        .outerjoin(latest, latest.c.config_id == AlgorithmConfig.id)
        .where(AlgorithmConfig.status == ConfigStatus.LIVE)
    ).one_or_none()
    if row is None:
        return None
    config, run_id, key = row
    return Live(
        config_id=config.id,
        algorithm=config.algorithm,
        version=config.version,
        options=ListOptions.model_validate(config.options),
        run_id=run_id,
        artifact_key=key,
    )


@dataclass(frozen=True)
class Loaded:
    run_id: uuid.UUID
    config_id: uuid.UUID
    model: Recommender


class ModelCache:
    """One model in memory. The next one loads in the background; the previous serves meanwhile."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._loader = ThreadPoolExecutor(1, "model-loader")
        self._loaded: Loaded | None = None
        self._loading: tuple[uuid.UUID, Future[None]] | None = None
        self._failed: tuple[uuid.UUID, float] | None = None

    def _load(self, run_id: uuid.UUID, config_id: uuid.UUID, key: str) -> None:
        try:
            model = training.read_model(key)
        except Exception as exc:
            logger.warning(
                "model not loaded", extra={"run_id": str(run_id), "error": type(exc).__name__}
            )
            with self._lock:
                self._failed = (run_id, time.monotonic())
        else:
            with self._lock:
                self._loaded = Loaded(run_id, config_id, model)

    def _ready(self, config_id: uuid.UUID, run_id: uuid.UUID | None = None) -> Loaded | None:
        loaded = self._loaded
        if loaded is None or loaded.config_id != config_id:
            return None
        return loaded if run_id in (None, loaded.run_id) else None

    def get(self, published: Live) -> Loaded:
        run_id, key = published.run_id, published.artifact_key
        if run_id is None or key is None:
            raise NoModel("not_trained")
        with self._lock:
            if ready := self._ready(published.config_id, run_id):
                return ready
            failed = self._failed
            if failed and failed[0] == run_id and time.monotonic() - failed[1] < RETRY_S:
                if previous := self._ready(published.config_id):
                    return previous
                raise NoModel("model_unavailable")
            if self._loading is None or self._loading[0] != run_id or self._loading[1].done():
                task = self._loader.submit(self._load, run_id, published.config_id, key)
                self._loading = (run_id, task)
            task = self._loading[1]
            # The previous model of the same configuration is nearly as good: no need to wait.
            if previous := self._ready(published.config_id):
                return previous
        try:
            task.result(timeout=WAIT_S)
        except TimeoutError:
            raise NoModel("model_loading") from None
        with self._lock:
            if ready := self._ready(published.config_id, run_id):
                return ready
        raise NoModel("model_unavailable")


models = ModelCache()
