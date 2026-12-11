from collections.abc import Iterator

import pytest

from app.queueing import get_queue, get_redis
from app.worker import ResilientWorker, create_worker
from app.worker_health import is_healthy


@pytest.fixture
def worker() -> Iterator[ResilientWorker]:
    worker = create_worker()
    worker.register_birth()  # type: ignore[no-untyped-call]
    yield worker
    worker.register_death()  # type: ignore[no-untyped-call]


def test_healthy_worker_passes_the_check(worker: ResilientWorker) -> None:
    worker.heartbeat()
    assert is_healthy(get_redis())


def test_record_expired_during_sleep_is_restored(worker: ResilientWorker) -> None:
    """BUG-001: the record expired while the computer slept."""
    get_redis().delete(worker.key)
    assert not is_healthy(get_redis())

    worker.heartbeat()

    assert is_healthy(get_redis())
    record = get_redis().hgetall(worker.key)
    assert {b"hostname", b"birth", b"state", b"last_heartbeat"} <= set(record)
    assert 0 < get_redis().ttl(worker.key) <= worker.worker_ttl + 60


def test_record_left_half_written_is_completed(worker: ResilientWorker) -> None:
    """What RQ's own heartbeat leaves after an expiry."""
    get_redis().delete(worker.key)
    get_redis().hset(worker.key, "last_heartbeat", "2026-12-11T18:25:42.243051Z")
    assert not is_healthy(get_redis())

    worker.heartbeat()
    assert is_healthy(get_redis())


def test_heartbeat_inside_a_pipeline_still_works(worker: ResilientWorker) -> None:
    get_redis().delete(worker.key)
    with get_redis().pipeline() as pipeline:
        worker.heartbeat(pipeline=pipeline)
        pipeline.execute()
    assert is_healthy(get_redis())


def test_no_worker_fails_the_check() -> None:
    assert not is_healthy(get_redis())


def test_jobs_run_in_a_forked_process() -> None:
    """As in production. Catches a wrong perform_job signature, which would fail every job."""
    from app.jobs import ping

    job = get_queue().enqueue(ping)
    create_worker().work(burst=True)
    assert job.get_status(refresh=True) == "finished"
    assert job.return_value() == "pong"
