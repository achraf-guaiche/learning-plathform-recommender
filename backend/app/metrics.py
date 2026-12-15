"""Prometheus metrics. Labels never contain ids, emails or query text."""

import logging
import os
import time
from collections.abc import Iterator

from prometheus_client import REGISTRY, CollectorRegistry, Histogram, multiprocess
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.registry import Collector
from rq import Queue, Worker
from rq.registry import FailedJobRegistry, StartedJobRegistry

from app.queueing import get_queue, get_redis, get_training_queue

logger = logging.getLogger(__name__)

# 0.3 is a bucket edge, so the 300 ms target is measured exactly.
LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2.5, 5, 10)

REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Time to answer a request",
    ["method", "route", "status"],
    buckets=LATENCY_BUCKETS,
)

JOB_DURATION = Histogram(
    "rq_job_duration_seconds",
    "Time to run a background job",
    ["function", "status"],
    buckets=(0.1, 0.5, 1, 5, 10, 30, 60, 300, 900, 3600),
)


def observe_request(method: str, route: str, status: int, seconds: float) -> None:
    # Status classes keep the number of series small.
    REQUEST_DURATION.labels(method, route, f"{status // 100}xx").observe(seconds)


def observe_job(function: str, succeeded: bool, started: float) -> None:
    status = "succeeded" if succeeded else "failed"
    JOB_DURATION.labels(function, status).observe(time.perf_counter() - started)


class QueueCollector(Collector):
    """Read from Redis at each scrape, so the API reports the queue even when the worker is down."""

    def collect(self) -> Iterator[GaugeMetricFamily]:
        up = GaugeMetricFamily("rq_up", "1 when Redis answers")
        jobs = GaugeMetricFamily("rq_jobs", "Jobs by state", labels=["state"])
        workers = GaugeMetricFamily("rq_workers", "Workers reporting to Redis")
        try:
            queues: list[Queue] = [get_queue(), get_training_queue()]
            counts = {
                "queued": sum(queue.count for queue in queues),
                "started": sum(StartedJobRegistry(queue=queue).count for queue in queues),
                "failed": sum(FailedJobRegistry(queue=queue).count for queue in queues),
            }
            worker_count = len(Worker.all(connection=get_redis()))
        except Exception as exc:  # the scrape must still answer
            logger.warning("queue metrics unavailable", extra={"error": type(exc).__name__})
            up.add_metric([], 0)
            yield up
            return
        up.add_metric([], 1)
        for state, count in counts.items():
            jobs.add_metric([state], count)
        workers.add_metric([], worker_count)
        yield from (up, jobs, workers)


_registered = False


def register_queue_collector() -> None:
    global _registered
    if not _registered and "PROMETHEUS_MULTIPROC_DIR" not in os.environ:
        REGISTRY.register(QueueCollector())
        _registered = True


def registry() -> CollectorRegistry:
    """Everything to report, whichever process of the API answers.

    With PROMETHEUS_MULTIPROC_DIR, each process writes its numbers in this folder, and they are
    added up here. Without it, there is only one process, and its own numbers are enough.
    """
    if "PROMETHEUS_MULTIPROC_DIR" not in os.environ:
        return REGISTRY
    everything = CollectorRegistry()
    multiprocess.MultiProcessCollector(everything)  # type: ignore[no-untyped-call]
    everything.register(QueueCollector())
    return everything
