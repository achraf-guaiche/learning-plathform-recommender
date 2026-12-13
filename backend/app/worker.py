"""Run with: python -m app.worker, or python -m app.worker training"""

import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any

from prometheus_client import CollectorRegistry, multiprocess, start_http_server
from rq import Queue, Worker
from rq.executions import Execution
from rq.job import Job
from rq.worker_registration import register
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.logs import configure_logging
from app.metrics import observe_job
from app.queueing import (
    QUEUE_NAME,
    TRAINING_QUEUE_NAME,
    get_queue,
    get_redis,
    get_training_queue,
)
from app.services import evaluation, training

# An idle worker reports to Redis shortly before this delay ends.
WORKER_TTL_S = 60


class ResilientWorker(Worker):
    """Restores its Redis record when it expired, for example while the computer slept.

    RQ's own heartbeat only refreshes the time, so the record would come back without its
    host name and state, and the health check would fail forever (BUG-001).
    """

    def heartbeat(self, timeout: int | None = None, pipeline: Any = None) -> None:
        if not self.connection.hexists(self.key, "hostname"):
            self.log.warning("Worker %s: record had expired; restoring it", self.name)
            # RQ stores the state apart from the rest of the record.
            record = {**self.serialize(), "state": self.get_state()}
            self.connection.hset(self.key, mapping=record)
            register(self)
        super().heartbeat(timeout, pipeline)

    def perform_job(self, job: Job, queue: Queue, execution: Execution) -> bool:
        # Runs in the forked process: metrics reach the main one through PROMETHEUS_MULTIPROC_DIR.
        started = time.perf_counter()
        succeeded = super().perform_job(job, queue, execution)
        observe_job(job.func_name or "unknown", succeeded, started)
        return succeeded


class TrainingWorker(ResilientWorker):
    """Also looks, every minute or two while idle, for nightly trainings and interrupted runs."""

    def run_maintenance_tasks(self) -> None:
        super().run_maintenance_tasks()  # type: ignore[no-untyped-call]
        try:
            with Session(get_engine()) as db:
                training.maintain(db)
                evaluation.maintain(db)
        except Exception as exc:  # the worker must survive a database restart
            self.log.warning("Worker %s: maintenance failed: %s", self.name, type(exc).__name__)
        finally:
            # A job runs in a copy of this process: it must not share an open connection.
            get_engine().dispose()


def serve_metrics(port: int = 9100) -> None:
    """Expose the metrics of every forked job process on one port."""
    directory = Path(os.environ["PROMETHEUS_MULTIPROC_DIR"])
    shutil.rmtree(directory, ignore_errors=True)  # values from a previous run
    directory.mkdir(parents=True)
    registry = CollectorRegistry()
    multiprocess.MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
    start_http_server(port, registry=registry)


def create_worker(queue_name: str = QUEUE_NAME) -> ResilientWorker:
    if queue_name == TRAINING_QUEUE_NAME:
        return TrainingWorker(
            [get_training_queue()],
            connection=get_redis(),
            worker_ttl=WORKER_TTL_S,
            maintenance_interval=60,
        )
    if queue_name != QUEUE_NAME:
        sys.exit(f"Unknown queue: {queue_name}")
    return ResilientWorker([get_queue()], connection=get_redis(), worker_ttl=WORKER_TTL_S)


if __name__ == "__main__":
    configure_logging(get_settings().log_level)
    if "PROMETHEUS_MULTIPROC_DIR" in os.environ:
        serve_metrics()
    create_worker(*sys.argv[1:2]).work(with_scheduler=True)
