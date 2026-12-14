"""What trainings and evaluations share: a row in the database for each, and a job that does it.

A run holds a PostgreSQL lock for as long as its process lives. PostgreSQL releases it when the
process disappears, for any reason, so a run that still says "running" without its lock was
interrupted.
"""

import logging
import platform
import resource
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from typing import Any

import numpy as np
import scipy
from botocore.exceptions import BotoCoreError, ClientError
from rq.exceptions import DuplicateJobError, NoSuchJobError
from rq.job import Job, JobStatus
from rq.timeouts import JobTimeoutException
from sqlalchemy import ColumnElement, Engine, func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models import EvaluationRun, ModelRun, RunStatus
from app.queueing import get_redis, get_training_queue
from app.recommenders.base import CannotLearn
from app.recommenders.registry import UnknownAlgorithm

logger = logging.getLogger(__name__)

type Table = type[ModelRun] | type[EvaluationRun]

TIMEOUT = timedelta(hours=2)
# Time for a request to reach the queue after its row is saved.
QUEUE_DELAY = timedelta(minutes=1)
INTERRUPTED = "Interrupted: the process stopped before the end. Start it again."


class Explained(Exception):
    """An error whose message is written for the team."""


def enqueue(job: str, run_id: uuid.UUID) -> None:
    # Two workers can notice the same forgotten run: the second job would do nothing.
    with suppress(DuplicateJobError):
        get_training_queue().enqueue(
            job,
            str(run_id),
            # One job per run, found again by maintain().
            job_id=str(run_id),
            unique=True,
            job_timeout=int(TIMEOUT.total_seconds()),
            result_ttl=0,
            failure_ttl=24 * 3600,
        )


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


def claim(db: Session, table: Table, run_id: uuid.UUID) -> bool:
    """False when it is already done or started."""
    claimed = db.scalar(
        update(table)
        .where(table.id == run_id, table.status == RunStatus.QUEUED)
        .values(status=RunStatus.RUNNING, started_at=datetime.now(UTC))
        .returning(table.id)
        .execution_options(synchronize_session=False)
    )
    db.commit()
    if claimed is None:
        logger.info("run already done or started", extra={"run_id": str(run_id)})
    return claimed is not None


def finish(db: Session, table: Table, run_id: uuid.UUID, status: RunStatus, **values: Any) -> bool:
    """Also saves what is waiting in the session, or nothing at all.

    False when the run was declared interrupted in the meantime.
    """
    finished = db.scalar(
        update(table)
        .where(table.id == run_id, table.status == RunStatus.RUNNING)
        .values(status=status, finished_at=datetime.now(UTC), **values)
        .returning(table.id)
        .execution_options(synchronize_session=False)
    )
    if finished is None:
        db.rollback()
        return False
    db.commit()
    return True


def describe(error: Exception) -> str:
    """For the team. Database and storage errors can contain addresses or data: only their type."""
    name = type(error).__name__
    if isinstance(error, Explained | CannotLearn):
        return str(error)[:500]
    if isinstance(error, JobTimeoutException):
        return f"Stopped: it took more than {TIMEOUT.total_seconds() / 3600:g} hours."
    if isinstance(error, MemoryError):
        return "Not enough memory."
    if isinstance(error, SQLAlchemyError):
        return f"The database refused or did not answer ({name})."
    if isinstance(error, BotoCoreError | ClientError):
        return f"The file storage refused or did not answer ({name})."
    if isinstance(error, UnknownAlgorithm):
        return f"The algorithm {error} does not exist any more."
    return f"{name}: {error}"[:500]


def versions() -> dict[str, str]:
    return {
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scipy": scipy.__version__,
        # Not imported here: only some algorithms need it.
        "scikit-learn": version("scikit-learn"),
        "onnxruntime": version("onnxruntime"),
    }


def peak_memory_mb() -> int:
    """Of the whole process."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024


def maintain(
    db: Session, table: Table, enqueue_again: Callable[[uuid.UUID], None], now: datetime
) -> None:
    _fail_interrupted(db, table)
    _queue_forgotten(db, table, enqueue_again, now)


def _fail_interrupted(db: Session, table: Table) -> None:
    for run_id in db.scalars(select(table.id).where(table.status == RunStatus.RUNNING)).all():
        # Obtained only if the process that held it is gone. Released by the commit.
        gone = db.scalar(select(func.pg_try_advisory_xact_lock(_lock_key(run_id))))
        if gone and finish(db, table, run_id, RunStatus.FAILED, error=INTERRUPTED):
            logger.warning("run interrupted", extra={"run_id": str(run_id)})
        db.commit()


def _queue_forgotten(
    db: Session, table: Table, enqueue_again: Callable[[uuid.UUID], None], now: datetime
) -> None:
    """Rows whose job never reached Redis, or was lost with it."""
    waiting = select(table.id).where(
        table.status == RunStatus.QUEUED, table.created_at < now - QUEUE_DELAY
    )
    for run_id in db.scalars(waiting).all():
        try:
            status = Job.fetch(str(run_id), connection=get_redis()).get_status()
        except NoSuchJobError:
            enqueue_again(run_id)
            continue
        if status in (JobStatus.FAILED, JobStatus.STOPPED, JobStatus.CANCELED):
            # The worker stopped before the work could begin.
            db.execute(
                update(table)
                .where(table.id == run_id, table.status == RunStatus.QUEUED)
                .values(status=RunStatus.FAILED, finished_at=now, error=INTERRUPTED)
                .execution_options(synchronize_session=False)
            )
    db.commit()
