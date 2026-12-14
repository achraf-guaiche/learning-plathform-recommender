import threading
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from botocore.exceptions import ClientError, EndpointConnectionError
from fastapi.testclient import TestClient
from redis.exceptions import ConnectionError as RedisConnectionError
from rq.timeouts import JobTimeoutException
from sqlalchemy import func, select, text, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.models import AlgorithmConfig, ModelRun, Role, RunStatus
from app.queueing import TRAINING_QUEUE_NAME, get_queue, get_training_queue
from app.recommenders import artifact, registry
from app.recommenders.algorithms.baselines import Random
from app.recommenders.base import Scored
from app.services import configs, runs, training
from app.storage import ensure_bucket, get_s3
from app.worker import TrainingWorker, create_worker
from tests.test_catalog import add
from tests.test_events import consenting
from tests.test_recommenders import Shortest, registered  # noqa: F401
from tests.test_roles import log_in, make_user

RUNS = "/api/v1/admin/model-runs"


@pytest.fixture
def config(session: Session) -> AlgorithmConfig:
    for number in range(4):
        add(session, f"Item {number}")
        consenting(session)
    return save(session)


@pytest.fixture(autouse=True, scope="module")
def bucket() -> None:
    ensure_bucket(get_settings().s3_models_bucket)


def save(session: Session, algorithm: str = "random", **params: Any) -> AlgorithmConfig:
    return configs.save(session, algorithm, params, make_user(session, Role.DEVELOPER).id)


def train(session: Session, config: AlgorithmConfig, **values: Any) -> ModelRun:
    """Ask, then do the work of the worker."""
    run = training.request(session, config.id)
    if values:
        session.execute(update(ModelRun).where(ModelRun.id == run.id).values(**values))
        session.commit()
    training.execute(session, run.id)
    session.refresh(run)
    return run


def stored(key: str | None) -> bytes | None:
    assert key is not None
    try:
        answer = get_s3().get_object(Bucket=get_settings().s3_models_bucket, Key=key)
    except ClientError:
        return None
    body: bytes = answer["Body"].read()
    return body


# Asking


def test_asking_twice_gives_one_training(
    client: TestClient, session: Session, config: AlgorithmConfig
) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    url = f"/api/v1/admin/configs/{config.id}/train"
    first, second = (client.post(url, headers=headers) for _ in range(2))
    assert (first.status_code, second.status_code) == (202, 202)
    assert first.json() == second.json()
    assert (first.json()["status"], first.json()["algorithm"]) == ("queued", "random")
    assert len(get_training_queue().jobs) == 1
    assert len(get_queue().jobs) == 0  # emails do not wait behind it

    other = save(session, seed=1)
    client.post(f"/api/v1/admin/configs/{other.id}/train", headers=headers)
    assert client.get(RUNS).json()["total"] == 2
    page = client.get(f"{RUNS}?config_id={config.id}").json()
    assert [run["id"] for run in page["items"]] == [first.json()["id"]]
    assert client.get(f"{RUNS}?page_size=1&page=2").json()["items"]

    training.execute(session, uuid.UUID(first.json()["id"]))
    again = client.post(url, headers=headers).json()
    assert again["id"] != first.json()["id"]


def test_an_unknown_configuration(client: TestClient, session: Session) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    url = f"/api/v1/admin/configs/{uuid.uuid4()}/train"
    assert client.post(url, headers=headers).status_code == 404


# Training


def test_a_training_is_recorded_with_its_model(
    client: TestClient, session: Session, config: AlgorithmConfig
) -> None:
    run = train(session, config)
    assert run.status == "succeeded"
    assert run.data and run.versions
    assert (run.data["learners"], run.data["simulated_learners"], run.data["items"]) == (4, 0, 4)
    assert set(run.versions) == {"python", "numpy", "scipy", "scikit-learn", "onnxruntime"}
    assert run.artifact_bytes == len(stored(run.artifact_key) or b"")
    assert training.read_model(run.artifact_key or "").recommend("someone", 3)

    log_in(client, session, make_user(session, Role.DEVELOPER))
    shown = client.get(RUNS).json()["items"][0]
    assert (shown["status"], shown["has_model"], shown["error"]) == ("succeeded", True, None)
    assert shown["memory_mb"] > 10
    assert "artifact_key" not in shown


def test_the_same_data_and_cutoff_give_the_same_file(
    session: Session, config: AlgorithmConfig
) -> None:
    cutoff = datetime.now(UTC) + timedelta(minutes=1)
    files = [stored(train(session, config, data_cutoff=cutoff).artifact_key) for _ in range(2)]
    assert files[0] is not None
    assert files[0] == files[1]


def test_a_failure_is_explained_and_keeps_the_previous_model(
    session: Session, config: AlgorithmConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = train(session, config)

    def fit(*_: object) -> None:
        raise ValueError("the matrix is empty")

    monkeypatch.setattr(Random, "fit", fit)
    bad = training.request(session, config.id)
    with pytest.raises(ValueError, match="empty"):
        training.execute(session, bad.id)
    session.refresh(bad)
    assert (bad.status, bad.error) == ("failed", "ValueError: the matrix is empty")
    assert bad.artifact_key is None
    session.refresh(good)
    assert good.status == "succeeded"
    assert stored(good.artifact_key)


def test_a_model_that_changes_when_saved_is_refused(
    session: Session, config: AlgorithmConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Forgetful(Random):
        def recommend(self, user_id: str, n: int) -> list[Scored]:
            return []

    monkeypatch.setattr(artifact, "load", lambda _: Forgetful())
    run = training.request(session, config.id)
    with pytest.raises(artifact.InvalidArtifact):
        training.execute(session, run.id)
    session.refresh(run)
    assert "other answers" in (run.error or "")
    assert stored(f"random/{config.id}/{run.id}.npz") is None  # no file is left behind


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (EndpointConnectionError(endpoint_url="http://secret-host"), "file storage"),
        (OperationalError("SELECT secret", {}, Exception("secret")), "database"),
        (JobTimeoutException("secret"), "more than 2 hours"),
        (MemoryError("secret"), "Not enough memory"),
        (registry.UnknownAlgorithm("old_one"), "old_one does not exist any more"),
    ],
)
def test_errors_are_clear_and_reveal_nothing(error: Exception, message: str) -> None:
    shown = runs.describe(error)
    assert message in shown
    assert "secret" not in shown


def test_only_the_latest_models_are_kept(session: Session, config: AlgorithmConfig) -> None:
    runs = [train(session, config) for _ in range(5)]
    for run in runs:
        session.refresh(run)
    assert [run.artifact_key is not None for run in runs] == [False, False, True, True, True]
    assert all(stored(run.artifact_key) for run in runs[2:])
    assert {run.status for run in runs} == {"succeeded"}
    assert stored(f"random/{config.id}/{runs[0].id}.npz") is None


def test_old_models_do_not_keep_deleted_data_for_ever(
    session: Session, config: AlgorithmConfig
) -> None:
    old = datetime.now(UTC) - timedelta(days=31)
    replaced, latest = train(session, config), train(session, config)
    second = save(session, seed=1)
    newest = train(session, second)
    for run in (replaced, latest, newest):
        run.data_cutoff = old
    session.commit()
    assert training.delete_old_models(session) == 2
    for run in (replaced, latest, newest):
        session.refresh(run)
    # Version 2 is the one trained every night: its model stays until a new one replaces it.
    assert (replaced.artifact_key, latest.artifact_key) == (None, None)
    assert stored(newest.artifact_key)


# Every night

NIGHT = datetime(2099, 5, 2, 3, tzinfo=UTC)


def nightly(session: Session) -> list[tuple[uuid.UUID, date | None, datetime]]:
    rows = session.scalars(select(ModelRun).where(ModelRun.nightly_for.is_not(None)))
    return [(run.config_id, run.nightly_for, run.data_cutoff) for run in rows]


def test_latest_night() -> None:
    minute = timedelta(minutes=1)
    assert training.latest_night(NIGHT) == NIGHT
    assert training.latest_night(NIGHT - minute) == NIGHT - timedelta(days=1)
    assert training.latest_night(NIGHT + timedelta(hours=20)) == NIGHT


@pytest.mark.usefixtures("registered")
def test_each_night_the_latest_trained_versions(session: Session, config: AlgorithmConfig) -> None:
    registry.register(Shortest)
    second, _untrained = save(session, seed=1), save(session, seed=2)
    other = save(session, "shortest_title")
    for trained in (config, second, other):
        train(session, trained)
    training.maintain(session, NIGHT + timedelta(hours=7))  # the computer was asleep at 3:00
    expected = {(second.id, NIGHT.date(), NIGHT), (other.id, NIGHT.date(), NIGHT)}
    assert set(nightly(session)) == expected
    training.maintain(session, NIGHT + timedelta(hours=8))
    assert len(nightly(session)) == 2

    # An algorithm that was removed from the code is not tried every night.
    registry._registered.pop("shortest_title")
    session.execute(update(ModelRun).values(status="succeeded"))
    session.commit()
    training.maintain(session, NIGHT + timedelta(days=1))
    assert len(nightly(session)) == 3


def test_a_failed_night_waits_for_the_next(session: Session, config: AlgorithmConfig) -> None:
    train(session, config)
    training.maintain(session, NIGHT)
    session.execute(
        update(ModelRun).where(ModelRun.nightly_for.is_not(None)).values(status="failed", error="x")
    )
    session.commit()
    training.maintain(session, NIGHT + timedelta(hours=1))
    assert len(nightly(session)) == 1
    training.maintain(session, NIGHT + timedelta(days=1))
    assert len(nightly(session)) == 2


def test_no_night_for_a_model_that_is_already_newer(
    session: Session, config: AlgorithmConfig
) -> None:
    train(session, config, data_cutoff=NIGHT + timedelta(minutes=5))
    training.maintain(session, NIGHT + timedelta(minutes=10))
    assert nightly(session) == []


# Interruptions


def test_only_a_dead_training_is_declared_interrupted(
    session: Session, config: AlgorithmConfig
) -> None:
    run = training.request(session, config.id)
    session.execute(update(ModelRun).values(status="running"))
    session.commit()
    with runs.alive(get_engine(), run.id):
        training.maintain(session)
        session.refresh(run)
        assert run.status == "running"
    training.maintain(session)
    session.refresh(run)
    assert (run.status, run.error) == ("failed", runs.INTERRUPTED)
    assert train(session, config).status == "succeeded"


def test_a_training_declared_interrupted_cannot_come_back(
    session: Session, config: AlgorithmConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = training.request(session, config.id)
    fit = Random.fit

    def declared_dead(self: Random, *arguments: Any) -> None:
        session.execute(update(ModelRun).values(status="failed", error=runs.INTERRUPTED))
        session.commit()
        fit(self, *arguments)

    monkeypatch.setattr(Random, "fit", declared_dead)
    training.execute(session, run.id)
    session.refresh(run)
    assert (run.status, run.artifact_key) == ("failed", None)
    assert stored(f"random/{config.id}/{run.id}.npz") is None


def test_a_request_lost_by_the_queue_is_queued_again(
    session: Session, config: AlgorithmConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(_: object) -> None:
        raise RedisConnectionError

    with monkeypatch.context() as broken:
        broken.setattr(training, "_enqueue", down)
        with pytest.raises(RedisConnectionError):
            training.request(session, config.id)
    run = session.scalars(select(ModelRun)).one()
    now = run.created_at
    training.maintain(session, now + timedelta(seconds=30))
    assert get_training_queue().job_ids == []
    for _ in range(2):
        training.maintain(session, now + timedelta(minutes=2))
        assert get_training_queue().job_ids == [str(run.id)]

    # The worker died between taking the job and starting the training.
    get_training_queue().jobs[0].set_status("failed")  # type: ignore[arg-type]
    training.maintain(session, now + timedelta(minutes=3))
    session.refresh(run)
    assert run.status == "failed"


def test_a_finished_run_is_not_trained_again(session: Session, config: AlgorithmConfig) -> None:
    run = train(session, config)
    finished = run.finished_at
    training.execute(session, run.id)
    session.refresh(run)
    assert run.finished_at == finished


# With real connections and processes


@pytest.fixture
def saved() -> Iterator[Callable[..., uuid.UUID]]:
    """Configurations that other connections can see, deleted at the end."""

    def make(**params: Any) -> uuid.UUID:
        with Session(get_engine()) as db:
            return configs.save(db, "random", params, make_user(db, Role.DEVELOPER).id).id

    yield make
    with Session(get_engine()) as db:
        db.execute(text("ALTER TABLE algorithm_configs DISABLE TRIGGER USER"))
        for table in ("model_runs", "algorithm_configs", "users"):
            db.execute(text(f"DELETE FROM {table}"))  # noqa: S608
        db.execute(text("ALTER TABLE algorithm_configs ENABLE TRIGGER USER"))
        db.commit()


def at_the_same_time(count: int, action: Callable[[Session], Any]) -> list[Any]:
    start, results = threading.Barrier(count), []

    def run() -> None:
        with Session(get_engine()) as db:
            start.wait()
            try:
                results.append(action(db))
            except Exception as exc:
                results.append(exc)

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return results


def test_simultaneous_requests_give_one_training(saved: Callable[..., uuid.UUID]) -> None:
    config_id = saved()
    ids = at_the_same_time(5, lambda db: training.request(db, config_id).id)
    assert len(set(ids)) == 1, ids
    assert get_training_queue().job_ids == [str(ids[0])]


def test_the_worker_trains_and_several_workers_share_one_night(
    saved: Callable[..., uuid.UUID],
) -> None:
    config_id = saved()
    with Session(get_engine()) as db:
        run_id = training.request(db, config_id).id
    worker = create_worker(TRAINING_QUEUE_NAME)
    assert isinstance(worker, TrainingWorker)
    worker.work(burst=True)
    with Session(get_engine()) as db:
        run = db.get_one(ModelRun, run_id)
        assert (run.status, run.error) == (RunStatus.SUCCEEDED, None)

    results = at_the_same_time(5, lambda db: training.maintain(db, NIGHT))
    assert results == [None] * 5
    with Session(get_engine()) as db:
        nights = select(func.count()).where(ModelRun.nightly_for.is_not(None))
        assert db.scalar(nights) == 1
    assert len(get_training_queue().job_ids) == 1


def test_the_worker_survives_a_database_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_: object) -> None:
        raise OperationalError("SELECT 1", {}, Exception("down"))

    monkeypatch.setattr(training, "maintain", fail)
    create_worker(TRAINING_QUEUE_NAME).run_maintenance_tasks()  # type: ignore[no-untyped-call]


def test_an_unknown_queue_is_refused() -> None:
    with pytest.raises(SystemExit, match="Unknown queue"):
        create_worker("other")
