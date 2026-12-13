import uuid
from collections.abc import Callable
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    AlgorithmConfig,
    AuditEntry,
    Content,
    Event,
    Feedback,
    Level,
    ModelRun,
    Progress,
    RecommendationLog,
    Role,
    Status,
    User,
)
from app.recommenders import dataset, registry
from app.recommenders.algorithms.baselines import Random
from app.recommenders.options import Candidate, ListOptions, pick
from app.services import configs, recommendations, serving, training
from app.storage import ensure_bucket, get_s3
from tests.test_catalog import add
from tests.test_events import consenting
from tests.test_recommenders import Shortest, registered  # noqa: F401
from tests.test_roles import log_in, make_user

URL = "/api/v1/recommendations"
HISTORY = "/api/v1/me/history"
CONFIGS = "/api/v1/admin/configs"
# Nothing but the order of the algorithm.
PLAIN = {"diversity_lambda": 1, "max_per_category": 50, "level_filter": "off"}


@pytest.fixture(autouse=True, scope="module")
def bucket() -> None:
    ensure_bucket(get_settings().s3_models_bucket)


@pytest.fixture
def user(session: Session) -> User:
    return consenting(session)


@pytest.fixture
def headers(client: TestClient, session: Session, user: User) -> dict[str, str]:
    return log_in(client, session, user)


@pytest.fixture
def items(session: Session) -> list[Content]:
    """Six contents, the first the most popular, the last opened by nobody."""
    contents = [
        add(session, f"Item {number}", tags=("design",) if number % 2 else ("programming",))
        for number in range(6)
    ]
    for rank, content in enumerate(contents):
        for _ in range(5 - rank):
            seen(session, consenting(session), content)
    return contents


def seen(
    session: Session, user: User, content: Content, type_: str = "open", value: Any = None
) -> None:
    session.add(
        Event(
            id=uuid.uuid4(),
            user_id=user.id,
            content_id=content.id,
            type=type_,
            value=value,
            session_id=uuid.uuid4(),
            occurred_at=datetime.now(UTC) - timedelta(hours=1),
        )
    )
    session.commit()


def finish(session: Session, user: User, content: Content) -> None:
    session.add(Progress(user_id=user.id, content_id=content.id, last_position_s=60, finished=True))
    session.commit()


def refuse(session: Session, user: User, content: Content) -> None:
    session.add(Feedback(user_id=user.id, content_id=content.id, not_interested=True))
    session.commit()


def publish(
    session: Session, algorithm: str = "event_count", *, options: Any = PLAIN, **params: Any
) -> ModelRun:
    admin = make_user(session, Role.ADMIN)
    config = configs.save(session, algorithm, params, admin.id, options)
    run = training.request(session, config.id)
    training.execute(session, run.id)
    configs.publish(session, config.id, admin.id)
    session.refresh(run)
    return run


_answers: list[str | None] = []


def ask(client: TestClient, url: str = URL) -> dict[str, Any]:
    response = client.get(url)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    body: dict[str, Any] = response.json()
    _answers.append(body["recommendation_id"])
    return body


def titles(body: dict[str, Any]) -> list[str]:
    return [item["content"]["title"] for item in body["items"]]


def last_log(session: Session) -> RecommendationLog:
    """Of the last call to ask()."""
    return session.get_one(RecommendationLog, uuid.UUID(_answers[-1] or ""))


# From the published model


def test_the_published_algorithm_answers_and_is_recorded(
    client: TestClient, session: Session, user: User, headers: None, items: list[Content]
) -> None:
    run = publish(session)
    body = ask(client, f"{URL}?limit=3")
    assert (body["algorithm"], body["config_version"]) == ("event_count", 1)
    assert titles(body) == ["Item 0", "Item 1", "Item 2"]
    first = body["items"][0]
    assert (first["content_id"], first["score"]) == (str(items[0].id), 5)
    assert first["reason"] == "Often opened"
    log = session.get_one(RecommendationLog, uuid.UUID(body["recommendation_id"]))
    assert (log.user_id, log.model_run_id, log.source) == (user.id, run.id, "model")
    assert log.items == [str(content.id) for content in items[:3]]
    assert (log.scores, log.fallback_items, log.problem) == ([5, 4, 3], 0, None)
    assert log.latency_ms > 0


@pytest.mark.usefixtures("registered")
def test_publishing_another_algorithm_applies_at_once(
    client: TestClient, session: Session, headers: None, items: list[Content]
) -> None:
    registry.register(Shortest)
    items[4].title = "It"
    session.commit()
    first = publish(session)
    assert titles(ask(client))[0] == "Item 0"
    publish(session, "shortest_title")
    body = ask(client)
    assert (body["algorithm"], titles(body)[0]) == ("shortest_title", "It")
    statuses = dict(session.execute(select(AlgorithmConfig.id, AlgorithmConfig.status)).all())
    assert sorted(statuses.values()) == ["live", "retired"]
    assert statuses[first.config_id] == "retired"


def test_a_new_training_is_used_without_publishing_again(
    client: TestClient, session: Session, headers: None, items: list[Content]
) -> None:
    run = publish(session)
    assert titles(ask(client))[0] == "Item 0"
    for _ in range(9):
        seen(session, consenting(session), items[3])
    new = training.request(session, run.config_id)
    session.execute(
        update(ModelRun)
        .where(ModelRun.id == new.id)
        .values(data_cutoff=datetime.now(UTC) + timedelta(minutes=1))
    )
    session.commit()
    training.execute(session, new.id)
    ask(client)  # the previous model can serve while the new one loads
    serving.models._loading[1].result(10)  # type: ignore[index]
    assert titles(ask(client))[0] == "Item 3"
    assert last_log(session).model_run_id == new.id


def test_never_hidden_finished_or_refused(
    client: TestClient, session: Session, user: User, headers: None, items: list[Content]
) -> None:
    run = publish(session)
    items[0].status = Status.HIDDEN  # after the training
    finish(session, user, items[1])
    refuse(session, user, items[2])
    session.add(
        Progress(user_id=user.id, content_id=items[3].id, last_position_s=1, completion=0.95)
    )
    session.commit()
    assert titles(ask(client)) == ["Item 4", "Item 5"]
    # The same without any model.
    get_s3().delete_object(Bucket=get_settings().s3_models_bucket, Key=run.artifact_key or "")
    session.execute(text("UPDATE model_runs SET artifact_key = NULL"))
    recommendations.popularity.clear()
    assert titles(ask(client)) == ["Item 4", "Item 5"]

    publish(session, options={**PLAIN, "exclude_completed": False})
    assert titles(ask(client)) == ["Item 1", "Item 3", "Item 4", "Item 5"]


def test_a_content_hidden_after_the_training_leaves_no_hole(
    client: TestClient, session: Session, headers: None, items: list[Content]
) -> None:
    publish(session)
    items[0].status = Status.HIDDEN
    session.commit()
    assert titles(ask(client, f"{URL}?limit=3")) == ["Item 1", "Item 2", "Item 3"]
    assert str(items[0].id) not in last_log(session).items


# The fallback


def test_popularity_completes_a_short_list(
    client: TestClient, session: Session, headers: None, items: list[Content]
) -> None:
    ratings = consenting(session)
    session.add(Feedback(user_id=ratings.id, content_id=items[4].id, rating=5))
    session.commit()
    publish(session, "bayesian_average")
    body = ask(client, f"{URL}?limit=3")
    assert titles(body) == ["Item 4", "Item 0", "Item 1"]
    assert [item["reason"] for item in body["items"]] == [
        "Well rated by learners",
        "Popular with learners",
        "Popular with learners",
    ]
    assert body["algorithm"] == "bayesian_average"
    log = last_log(session)
    assert (log.source, log.fallback_items, log.problem) == ("mixed", 2, None)

    publish(session, "bayesian_average", options={**PLAIN, "fallback": "none"})
    assert titles(ask(client)) == ["Item 4"]


def broken_file(session: Session, run: ModelRun) -> None:
    get_s3().put_object(
        Bucket=get_settings().s3_models_bucket, Key=run.artifact_key or "", Body=b"damaged"
    )


def missing_file(session: Session, run: ModelRun) -> None:
    get_s3().delete_object(Bucket=get_settings().s3_models_bucket, Key=run.artifact_key or "")


def no_model(session: Session, run: ModelRun) -> None:
    run.artifact_key = None
    session.commit()


def nothing_live(session: Session, run: ModelRun) -> None:
    session.execute(text("UPDATE algorithm_configs SET status = 'retired'"))


@pytest.mark.parametrize(
    ("damage", "problem"),
    [
        (broken_file, "model_unavailable"),
        (missing_file, "model_unavailable"),
        (no_model, "not_trained"),
        (nothing_live, "not_published"),
    ],
)
def test_without_a_working_model_popularity_answers_and_the_log_says_why(
    client: TestClient,
    session: Session,
    headers: None,
    items: list[Content],
    damage: Callable[[Session, ModelRun], None],
    problem: str,
) -> None:
    # Even when the configuration asks for no fallback.
    damage(session, publish(session, options={**PLAIN, "fallback": "none"}))
    body = ask(client)
    assert (body["algorithm"], body["config_version"]) == ("unique_learners", None)
    # Without any configuration the options are the defaults: at most 4 of one category.
    count = 4 if problem == "not_published" else 6
    assert titles(body) == [f"Item {number}" for number in range(count)]
    assert body["items"][-1]["reason"] == (
        "Popular with learners" if count == 4 else "Recently added"
    )
    log = last_log(session)
    assert (log.source, log.fallback_items, log.problem) == ("popularity", count, problem)
    assert log.model_run_id is None


def test_a_mistake_in_an_algorithm_does_not_reach_the_learner(
    client: TestClient,
    session: Session,
    headers: None,
    items: list[Content],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    publish(session, "random")

    def fail(*_: object) -> None:
        raise ZeroDivisionError

    for method in ("recommend", "explain"):
        with monkeypatch.context() as broken:
            broken.setattr(Random, method, fail)
            assert titles(ask(client))[0] == "Item 0"
        assert last_log(session).problem == "algorithm_failed"


def test_a_slow_storage_does_not_slow_the_list(
    client: TestClient,
    session: Session,
    headers: None,
    items: list[Content],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = publish(session)
    release: Future[None] = Future()
    read = training.read_model
    calls = []

    def slow(key: str) -> Any:
        calls.append(key)
        release.result(10)
        return read(key)

    monkeypatch.setattr(training, "read_model", slow)
    monkeypatch.setattr(serving, "WAIT_S", 0.01)
    for _ in range(3):
        assert len(titles(ask(client))) == 6
        assert last_log(session).problem == "model_loading"
    assert calls == [run.artifact_key]  # loaded once, not once per request
    release.set_result(None)
    serving.models._loading[1].result(10)  # type: ignore[index]
    assert ask(client)["algorithm"] == "event_count"
    assert len(calls) == 1


def test_a_failed_load_is_tried_again_later(
    session: Session, items: list[Content], monkeypatch: pytest.MonkeyPatch
) -> None:
    run = publish(session)
    published = serving.live(session)
    assert published is not None
    good = training.read_model
    calls = []

    def fail(key: str) -> Any:
        calls.append(key)
        raise ConnectionError

    monkeypatch.setattr(training, "read_model", fail)
    for _ in range(3):
        with pytest.raises(serving.NoModel, match="model_unavailable"):
            serving.models.get(published)
    assert len(calls) == 1
    monkeypatch.setattr(training, "read_model", good)
    monkeypatch.setattr(serving, "RETRY_S", 0)
    assert serving.models.get(published).run_id == run.id


def test_popularity_is_the_measure_of_unique_learners(
    session: Session, items: list[Content], user: User
) -> None:
    for _ in range(4):
        seen(session, user, items[5], "play", 1)
    seen(session, user, items[4], "favorite", False)
    seen(session, user, items[4], "dislike", True)
    seen(session, user, items[4], "impression", 1)
    without_consent = make_user(session, Role.LEARNER)
    seen(session, without_consent, items[4])
    simulated = consenting(session)
    simulated.is_simulated, simulated.password_hash = True, "!"
    seen(session, simulated, items[3], "like", True)
    algorithm = registry.get("unique_learners")
    model = algorithm()
    model.fit(dataset.load(session, datetime.now(UTC)), algorithm.params_model())
    counts = recommendations.popularity.get(session)
    assert dict(counts) == dict(model.recommend("anyone", 10))
    assert dict(counts)[str(items[5].id)] == 1


# The shared options


def candidate(name: str, score: float, category: str = "a", *tags: str) -> Candidate:
    return Candidate(name, score, category, frozenset(tags))


def picked(pool: list[Candidate], n: int, **options: Any) -> str:
    return "".join(c.content_id for c in pick(pool, [], n, ListOptions(**options)))


def test_diversity_moves_similar_contents_down() -> None:
    pool = [
        candidate("a", 1.0, "x", "python"),
        candidate("b", 0.9, "x", "python"),
        candidate("c", 0.8, "x", "design"),
        candidate("d", 0.0, "x", "music"),
    ]
    assert picked(pool, 4, diversity_lambda=1) == "abcd"
    # b: 0.8 * 0.9 - 0.2 * 1 = 0.52; c: 0.8 * 0.8 = 0.64
    assert picked(pool, 4) == "acbd"
    # b: 0.3 * 0.9 - 0.7 = -0.43; d: 0
    assert picked(pool, 4, diversity_lambda=0.3) == "acdb"


def test_the_scale_of_the_scores_does_not_matter() -> None:
    scores = [(1, "python"), (0.9, "python"), (0.8, "design"), (0, "music")]
    for scale in (1, 1000):
        pool = [candidate(str(i), s * scale + 5, "x", t) for i, (s, t) in enumerate(scores)]
        assert picked(pool, 4) == "0213"


def test_one_category_does_not_fill_the_list() -> None:
    pool = [candidate(str(i), 9 - i, "a") for i in range(6)] + [candidate("x", 1, "b")]
    assert picked(pool, 5, max_per_category=2, diversity_lambda=1) == "01x"
    # What was already chosen counts.
    chosen = pick(pool, [candidate("z", 9, "a")], 3, ListOptions(max_per_category=2))
    assert [c.content_id for c in chosen] == ["z", "0", "x"]


def test_the_category_limit_looks_beyond_the_first_contents(
    client: TestClient, session: Session, headers: None
) -> None:
    for number in range(60):
        add(session, f"Same {number}", age_days=number)
    add(session, "Other", category="mathematics", age_days=100)
    assert "Other" in titles(ask(client))
    assert len(titles(ask(client))) == 5  # 4 and 1


@pytest.mark.parametrize(
    ("finished", "expected"),
    [
        (None, {"Easy", "Easy 2", "Middle", "Middle 2", "Hard", "Hard 2"}),
        ("Easy", {"Easy 2", "Middle", "Middle 2"}),
        ("Middle", {"Middle 2", "Hard", "Hard 2", "Easy", "Easy 2"}),
        ("Hard", {"Hard 2", "Easy", "Easy 2", "Middle", "Middle 2"}),
    ],
)
def test_never_far_above_the_learner(
    client: TestClient,
    session: Session,
    user: User,
    headers: None,
    finished: str | None,
    expected: set[str],
) -> None:
    contents = {
        title: add(session, title, level=level)
        for name, level in zip(("Easy", "Middle", "Hard"), Level, strict=True)
        for title in (name, f"{name} 2")
    }
    for title in ("Easy", "Easy 2"):  # the most popular
        seen(session, consenting(session), contents[title])
    publish(session, "random", options={"max_per_category": 50})
    if finished:
        finish(session, user, contents[finished])
    found = titles(ask(client))
    assert set(found) == expected
    if finished in ("Middle", "Hard"):
        # Easier contents come last, though they are the most popular.
        easier = len(expected) - (3 if finished == "Middle" else 1)
        order = list(Level)
        limit = order.index(contents[finished].level)
        assert all(order.index(contents[t].level) < limit for t in found[-easier:])
        assert all(order.index(contents[t].level) >= limit for t in found[:-easier])


def test_the_length_of_the_list(
    client: TestClient, session: Session, headers: None, items: list[Content]
) -> None:
    publish(session, options={**PLAIN, "top_n": 2})
    assert len(ask(client)["items"]) == 2
    assert len(ask(client, f"{URL}?limit=4")["items"]) == 4
    assert client.get(f"{URL}?limit=51").status_code == 422
    assert client.get(f"{URL}?limit=0").status_code == 422


# Consent


def test_without_consent_topics_decide_and_nothing_is_recorded(
    client: TestClient, session: Session, items: list[Content]
) -> None:
    publish(session, "random")
    learner = make_user(session, Role.LEARNER)
    learner.interests = ["design"]
    session.commit()
    log_in(client, session, learner)
    body = ask(client)
    assert (body["recommendation_id"], body["algorithm"]) == (None, "topics")
    # Design: 1, 3, 5. Then the others, by popularity.
    assert titles(body)[:2] == ["Item 1", "Item 3"]
    assert set(titles(body)[:3]) == {"Item 1", "Item 3", "Item 5"}
    assert [i["reason"] for i in body["items"]][1:4] == [
        "Popular in your topics",
        "New in your topics",
        "Popular with learners",
    ]
    # What they did changes nothing, except what is hidden.
    finish(session, learner, items[2])
    seen(session, learner, items[4])
    session.add(Feedback(user_id=learner.id, content_id=items[4].id, favorite=True, rating=5))
    refuse(session, learner, items[0])
    recommendations.popularity.clear()
    expected = [title for title in titles(body) if title not in ("Item 0", "Item 2")]
    assert titles(ask(client)) == expected
    ask(client, f"/api/v1/contents/{items[1].id}/similar")
    assert session.scalars(select(RecommendationLog)).all() == []


def test_a_learner_without_topics_gets_what_is_popular(
    client: TestClient, session: Session, items: list[Content]
) -> None:
    log_in(client, session, make_user(session, Role.LEARNER))
    body = ask(client, f"{URL}?limit=2")
    assert body["algorithm"] == "unique_learners"
    assert len(body["items"]) == 2


def test_withdrawing_consent_stops_the_model_at_once(
    client: TestClient, session: Session, headers: dict[str, str], items: list[Content]
) -> None:
    publish(session)
    assert ask(client)["algorithm"] == "event_count"
    client.put("/api/v1/auth/me/consent", json={"allow": False}, headers=headers)
    assert ask(client)["recommendation_id"] is None
    assert len(session.scalars(select(RecommendationLog)).all()) == 1


def test_lists_belong_to_the_person_asking(
    client: TestClient, session: Session, user: User, items: list[Content]
) -> None:
    other = consenting(session)
    finish(session, other, items[0])
    publish(session)
    log_in(client, session, user)
    assert "Item 0" in titles(ask(client, f"{URL}?user_id={other.id}"))
    assert last_log(session).user_id == user.id
    log_in(client, session, other)
    assert "Item 0" not in titles(ask(client))
    client.cookies.clear()
    assert client.get(URL).status_code == 401
    assert client.get(f"/api/v1/contents/{items[0].id}/similar").status_code == 401


def test_deleting_the_history_deletes_the_lists(
    client: TestClient,
    session: Session,
    user: User,
    headers: dict[str, str],
    items: list[Content],
) -> None:
    other = consenting(session)
    log_in(client, session, other)
    ask(client)
    headers = log_in(client, session, user)
    ask(client, f"{URL}?limit=1")
    ask(client, f"/api/v1/contents/{items[2].id}/similar?limit=1")
    ask(client)

    def mine() -> int:
        logs = select(RecommendationLog).where(RecommendationLog.user_id == user.id)
        return len(session.scalars(logs).all())

    assert mine() == 3
    # About one content: lists that show it, or made while looking at it.
    client.delete(f"{HISTORY}/{items[2].id}", headers=headers)
    assert mine() == 1
    client.delete(HISTORY, headers=headers)
    assert mine() == 0
    assert session.scalars(select(RecommendationLog.user_id)).all() == [other.id]


def test_what_was_only_suggested_is_not_in_the_history(
    client: TestClient, session: Session, user: User, headers: dict[str, str], items: list[Content]
) -> None:
    list_id = uuid.UUID(ask(client)["recommendation_id"])
    seen(session, user, items[0], "impression", 1)
    page = client.get(HISTORY).json()
    assert (page["items"], page["total"], page["suggestion_lists"]) == ([], 0, 1)
    # Opened from the list: in the history, where being shown is not counted as an action.
    seen(session, user, items[0], "click", 1)
    seen(session, user, items[0])
    page = client.get(HISTORY).json()
    assert [(item["title"], item["events"]) for item in page["items"]] == [("Item 0", 2)]
    client.delete(HISTORY, headers=headers)
    assert session.get(RecommendationLog, list_id) is None
    assert session.scalars(select(Event).where(Event.user_id == user.id)).all() == []
    assert client.get(HISTORY).json()["suggestion_lists"] == 0


# Similar contents


def test_similar_contents_share_tags(
    client: TestClient, session: Session, user: User, headers: None
) -> None:
    both = ("programming", "design")
    source = add(session, "Source", tags=both)
    same = add(session, "Same", tags=both)
    add(session, "Half", tags=("design",))
    add(session, "Other category", tags=("design",), category="mathematics")
    add(session, "Unrelated", tags=("history",))
    add(session, "Hidden", tags=both, status=Status.HIDDEN)
    finish(session, user, add(session, "Finished", tags=both))
    refuse(session, user, add(session, "Refused", tags=both))
    url = f"/api/v1/contents/{source.id}/similar"
    body = ask(client, url)
    assert titles(body) == ["Same", "Half", "Other category"]
    assert [item["score"] for item in body["items"]] == [1, 0.5, 0.5]
    assert body["items"][0]["reason"] == "Also about Design and Programming"
    assert (body["algorithm"], body["config_version"]) == ("shared_tags", None)
    log = last_log(session)
    assert (log.source, log.similar_to, log.items[0]) == ("similar", source.id, str(same.id))
    assert str(log.id) == body["recommendation_id"]
    assert titles(ask(client, f"{url}?limit=1")) == ["Same"]
    assert ask(client, f"/api/v1/contents/{add(session, 'No tag').id}/similar")["items"] == []
    source.status = Status.DRAFT
    session.commit()
    assert client.get(url).status_code == 404


# Publishing


def test_only_a_trained_configuration_can_be_published(
    client: TestClient, session: Session
) -> None:
    admin = make_user(session, Role.ADMIN)
    headers = log_in(client, session, admin)
    first, second = (
        client.post(CONFIGS, json={"algorithm": "random"}, headers=headers).json()["id"]
        for _ in range(2)
    )
    assert client.post(f"{CONFIGS}/{first}/publish", headers=headers).status_code == 409
    for id_ in (first, second):
        run = training.request(session, uuid.UUID(id_))
        training.execute(session, run.id)
        for _ in range(2):  # publishing again changes nothing
            response = client.post(f"{CONFIGS}/{id_}/publish", headers=headers)
            assert (response.status_code, response.json()["status"]) == (200, "live")
    entries = session.scalars(select(AuditEntry).order_by(AuditEntry.id)).all()
    assert [(e.action, e.actor_id, e.target_id, e.details) for e in entries] == [
        ("config.published", admin.id, first, {"from": "none", "to": "random v1"}),
        ("config.published", admin.id, second, {"from": "random v1", "to": "random v2"}),
    ]
    missing = client.post(f"{CONFIGS}/{uuid.uuid4()}/publish", headers=headers)
    assert missing.status_code == 404


def test_the_database_accepts_one_published_version(session: Session) -> None:
    author = make_user(session, Role.DEVELOPER).id
    for _ in range(2):
        configs.save(session, "random", {}, author)
    with pytest.raises(IntegrityError):
        session.execute(text("UPDATE algorithm_configs SET status = 'live'"))


def test_the_published_version_is_trained_every_night(session: Session) -> None:
    published = publish(session, "random", seed=1)
    admin = make_user(session, Role.ADMIN)
    later = configs.save(session, "random", {"seed": 2}, admin.id)
    training.execute(session, training.request(session, later.id).id)
    night = datetime(2099, 5, 2, 3, tzinfo=UTC)
    training.maintain(session, night)
    trained = session.scalars(select(ModelRun.config_id).where(ModelRun.nightly_for.is_not(None)))
    assert set(trained) == {published.config_id, later.id}


def test_options_are_saved_with_each_version(client: TestClient, session: Session) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    body = {"algorithm": "random", "options": {"top_n": 5}}
    saved = client.post(CONFIGS, json=body, headers=headers).json()
    assert saved["options"] == ListOptions(top_n=5).model_dump()  # complete
    for wrong in ({"top_n": 0}, {"nope": 1}, {"level_filter": "all"}):
        response = client.post(
            CONFIGS, json={"algorithm": "random", "options": wrong}, headers=headers
        )
        assert response.status_code == 422
        field = response.json()["error"]["fields"][0]["field"]
        assert field == f"body.options.{next(iter(wrong))}"
    shown = client.get("/api/v1/admin/algorithms").json()[0]["options_schema"]["properties"]
    assert {name: option["default"] for name, option in shown.items()} == {
        "top_n": 10,
        "exclude_completed": True,
        "diversity_lambda": 0.8,
        "max_per_category": 4,
        "level_filter": "same_or_next",
        "fallback": "popularity",
    }
