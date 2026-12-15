import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import (
    AlgorithmConfig,
    Content,
    EvaluationResult,
    EvaluationRun,
    Event,
    Feedback,
    Level,
    Progress,
    Role,
    User,
)
from app.queueing import get_training_queue
from app.recommenders import dataset, metrics, registry
from app.recommenders.algorithms.baselines import Random
from app.recommenders.algorithms.popularity import INTEREST
from app.recommenders.dataset import Dataset
from app.recommenders.options import ListOptions
from app.services import configs, evaluation, recommendations, runs, simulator
from tests.test_catalog import add
from tests.test_dataset import content, did, learner
from tests.test_recommendations import publish
from tests.test_recommenders import Shortest, registered  # noqa: F401
from tests.test_roles import log_in, make_user

URL = "/api/v1/admin/evaluations"
TRAIN_END = datetime(2026, 11, 1, tzinfo=UTC)
TEST_START = datetime(2026, 11, 10, tzinfo=UTC)
CUTOFF = datetime(2026, 11, 20, tzinfo=UTC)
HOUR = timedelta(hours=1)
BEFORE, DURING, AFTER = TRAIN_END - HOUR, TRAIN_END + HOUR, TEST_START + HOUR
LONG_AGO = TRAIN_END - timedelta(days=60)


# Metrics, calculated by hand

SHOWN = ["a", "b", "c", "d", "e"]
RELEVANT = {"b", "e", "x"}


def test_precision_recall_and_ndcg() -> None:
    assert metrics.precision(SHOWN, RELEVANT, 5) == 2 / 5
    assert metrics.recall(SHOWN, RELEVANT, 5) == 2 / 3
    # (1/log2(3) + 1/log2(6)) / (1 + 1/log2(3) + 1/2)
    assert metrics.ndcg(SHOWN, RELEVANT, 5) == pytest.approx(1.017785 / 2.130930, abs=1e-5)
    assert metrics.precision(SHOWN, RELEVANT, 2) == 1 / 2
    assert metrics.recall(SHOWN, RELEVANT, 2) == 1 / 3
    assert metrics.ndcg(SHOWN, RELEVANT, 2) == pytest.approx(0.630930 / 1.630930, abs=1e-5)
    # Perfect, although a list of 2 cannot contain the three.
    assert metrics.ndcg(["x", "b"], RELEVANT, 2) == 1


def test_short_and_empty_lists() -> None:
    assert metrics.precision(["b"], RELEVANT, 5) == 1 / 5  # empty places are not forgiven
    assert (metrics.recall([], RELEVANT, 5), metrics.ndcg([], RELEVANT, 5)) == (0, 0)
    assert np.isnan(metrics.recall(SHOWN, set(), 5))
    assert np.isnan(metrics.ndcg(SHOWN, set(), 5))


def test_diversity_and_novelty() -> None:
    one, same, half = frozenset("ab"), frozenset("ab"), frozenset("bc")
    # Pairs: identical 0, then twice 1 - 1/3.
    assert metrics.diversity([one, same, half]) == pytest.approx((0 + 2 / 3 + 2 / 3) / 3)
    assert np.isnan(metrics.diversity([one]))
    assert metrics.self_information(7, 7) == 0  # everyone knows it
    assert metrics.self_information(3, 7) == 1  # (3 + 1) / (7 + 1): one half
    assert metrics.self_information(0, 7) == 3


def test_intervals_follow_the_theory() -> None:
    values = np.random.default_rng(0).normal(0.5, 0.1, 400)
    first, again = (metrics.estimate({"a": values}, seed=1)["a"] for _ in range(2))
    assert first == again
    assert first.low is not None
    assert first.high is not None
    # 1.96 standard errors on each side.
    margin = 1.96 * values.std() / 20
    assert first.value == pytest.approx(values.mean(), abs=1e-6)
    assert first.value - first.low == pytest.approx(margin, rel=0.15)
    assert first.high - first.value == pytest.approx(margin, rel=0.15)
    assert metrics.estimate({"a": values}, seed=2)["a"] != first


def test_algorithms_are_compared_on_the_same_learners() -> None:
    one = np.random.default_rng(0).random(50)
    columns = {"one": one, "better": one + 0.1, "gain": (one + 0.1) - one}
    found = metrics.estimate(columns, seed=1)
    assert found["one"].low is not None
    assert found["better"].low == pytest.approx(found["one"].low + 0.1, abs=1e-5)
    assert found["gain"][:3] == pytest.approx((0.1, 0.1, 0.1), abs=1e-5)


def test_learners_without_a_number_are_left_out() -> None:
    columns = {
        "a": np.array([1, np.nan, 0]),
        "b": np.full(3, np.nan),
        "c": np.array([1, *[np.nan] * 2]),
    }
    found = metrics.estimate(columns, seed=1)
    assert (found["a"].value, found["a"].learners) == (0.5, 2)
    assert "b" not in found
    assert found["c"] == (1, None, None, 1)  # no interval from one learner


def test_errors_of_predicted_ratings() -> None:
    errors = np.array([1, -2, 0.5])
    assert metrics.mae(errors) == pytest.approx(3.5 / 3)
    assert metrics.mean_squared(errors) == pytest.approx((1 + 4 + 0.25) / 3)
    assert metrics.rmse(errors) == pytest.approx(1.322876, abs=1e-6)  # root of 1.75
    nothing = np.array([], dtype=np.float64)
    assert np.isnan(metrics.mae(nothing))
    assert np.isnan(metrics.rmse(nothing))


def test_rmse_is_the_root_of_the_average_of_squares() -> None:
    squares = np.random.default_rng(0).uniform(0, 4, 100)
    averaged = metrics.estimate({"squares": squares}, seed=1)["squares"]
    found = metrics.root(averaged)
    assert found.value == pytest.approx(squares.mean() ** 0.5, abs=1e-6)
    assert found.low == pytest.approx(averaged.low**0.5, abs=1e-6)  # type: ignore[operator]
    assert found.high == pytest.approx(averaged.high**0.5, abs=1e-6)  # type: ignore[operator]
    assert found.learners == 100
    assert metrics.root(metrics.Estimate(4, None, None, 1)) == (2, None, None, 1)


# The split


def test_boundaries_are_shares_of_the_activity(session: Session) -> None:
    user, item = learner(session, LONG_AGO), content(session, "Item")
    simulated = learner(session, LONG_AGO)
    simulated.is_simulated, simulated.password_hash = True, "!"
    for hour in range(10):
        did(session, user, item, "open", at=LONG_AGO + hour * HOUR)
        did(session, simulated, item, "open", at=LONG_AGO + (100 + hour) * HOUR)
    for _ in range(30):  # shown many times at the end: not activity
        did(session, user, item, "impression", 1, at=LONG_AGO + 9 * HOUR)
    did(session, user, item, "open", at=CUTOFF + HOUR)

    def cut(**options: Any) -> list[int]:
        moments = dataset.boundaries(session, CUTOFF, (0.5, 0.8), INTEREST, **options)
        return [round((moment - LONG_AGO) / HOUR) for moment in moments]

    assert cut(include_simulated=False) == [4, 7]
    assert cut() == [9, 105]
    session.execute(delete(Event))
    assert cut() == []


@pytest.fixture
def fixed_split(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(dataset, "boundaries", lambda *_, **__: [TRAIN_END, TEST_START])


def ask(session: Session, *config_list: AlgorithmConfig, **options: Any) -> EvaluationRun:
    settings = {"part": "validation", "split": "70/15/15", "k": [2, 5], "seed": 42}
    return evaluation.request(
        session,
        [config.id for config in config_list],
        make_user(session, Role.DEVELOPER).id,
        **{**settings, "data_cutoff": CUTOFF, **options},
    )


def prepare(session: Session, part: str = "validation") -> evaluation.Problem:
    run = EvaluationRun(part=part, split="70/15/15", k=[5], seed=1, data_cutoff=CUTOFF)
    return evaluation.prepare(session, run)


def save(session: Session, algorithm: str = "random", **params: Any) -> AlgorithmConfig:
    return configs.save(session, algorithm, params, make_user(session, Role.DEVELOPER).id)


def opinion(session: Session, user: User, item: Content, at: datetime, **values: Any) -> None:
    session.add(Feedback(user_id=user.id, content_id=item.id, updated_at=at, **values))
    session.commit()


def old_content(session: Session, title: str, **options: Any) -> Content:
    item = content(session, title, **options)
    item.created_at = item.published_at = LONG_AGO
    session.commit()
    return item


@pytest.mark.usefixtures("fixed_split")
def test_what_there_is_to_find(session: Session) -> None:
    names = ("finished", "kept", "rated", "badly rated", "removed", "opened", "known", "later")
    items = {name: old_content(session, name) for name in names}
    user, refusing = learner(session, LONG_AGO), learner(session, LONG_AGO)
    did(session, user, items["opened"], "open", at=BEFORE)
    did(session, user, items["finished"], "complete", 0.95, at=DURING)
    did(session, user, items["kept"], "favorite", True, at=DURING)
    did(session, user, items["removed"], "favorite", True, at=DURING)
    did(session, user, items["removed"], "favorite", False, at=DURING + HOUR)
    did(session, user, items["opened"], "open", at=DURING)
    opinion(session, user, items["rated"], DURING, rating=4)
    opinion(session, user, items["badly rated"], DURING, rating=3)
    opinion(session, user, items["opened"], BEFORE, rating=2)  # known when the part starts
    # Kept before, finished now: not a discovery.
    did(session, user, items["known"], "favorite", True, at=BEFORE)
    did(session, user, items["known"], "complete", 1.0, at=DURING)
    did(session, user, items["later"], "complete", 1.0, at=AFTER)
    opinion(session, refusing, items["kept"], BEFORE, not_interested=True)

    def found(part: str) -> list[set[str]]:
        titles = {str(item.id): name for name, item in items.items()}
        learners = prepare(session, part).learners.values()
        return [{titles[id_] for id_ in one.relevant} for one in learners]

    assert found("validation") == [{"finished", "kept", "rated"}]
    assert found("test") == [{"later"}]
    ratings = prepare(session, "validation").ratings
    assert ratings == {str(user.id): {str(items["rated"].id): 4, str(items["badly rated"].id): 3}}
    assert prepare(session, "test").ratings == {}

    # Someone who withdraws disappears.
    user.consent_at = None
    session.commit()
    with pytest.raises(runs.Explained, match="Nobody finished"):
        prepare(session)


@pytest.mark.usefixtures("fixed_split")
def test_new_items_and_new_learners(session: Session) -> None:
    known, new, late = (old_content(session, name) for name in ("known", "new", "late"))
    late.created_at = DURING
    session.commit()
    regular, newcomer = learner(session, LONG_AGO), learner(session, DURING)
    did(session, regular, known, "open", at=BEFORE)
    for user, item in ((regular, new), (newcomer, known), (newcomer, late)):
        did(session, user, item, "complete", 1.0, at=DURING + HOUR)
    problem = prepare(session)
    assert problem.cold_items == {str(new.id)}
    assert problem.cold_learners == {str(newcomer.id)}
    # Published too late for a list made at the start.
    assert (problem.data["relevant"], problem.data["unavailable"]) == (2, 1)

    measured = evaluation.measure(problem, Random, Random.params_model(), ListOptions(), [2])
    rows = {
        (row.metric, row.learner_group): row
        for row in evaluation.summarize(
            problem, [evaluation.Contender("random", None, measured)], [2], 1
        )
    }
    assert (rows["cold_item_recall", "all"].value, rows["cold_item_recall", "all"].learners) == (
        1,
        1,
    )
    assert rows["cold_learner_recall", "all"].learners == 1
    assert rows["coverage", "all"].value == 1
    assert rows["fill_rate", "real"].value == 1
    assert ("recall", "simulated") not in rows


# Nothing from the future


@pytest.mark.usefixtures("fixed_split")
def test_later_activity_changes_the_answers_never_the_lists(session: Session) -> None:
    items = [old_content(session, f"Item {i}", category="health") for i in range(8)]
    users = [learner(session, LONG_AGO) for _ in range(4)]
    for user, item in zip(users, items, strict=False):
        did(session, user, item, "open", at=BEFORE)
        did(session, user, items[7], "complete", 1.0, at=DURING)

    def lists() -> dict[str, list[list[str]]]:
        problem = prepare(session)
        return {
            algorithm.name: evaluation.measure(
                problem, algorithm, algorithm.params_model(), ListOptions(), [5]
            ).lists
            for algorithm in registry.all_algorithms()
        }

    before = lists()
    for user in users:
        for item in items[4:]:
            did(session, user, item, "open", at=DURING)
            did(session, user, item, "click", 1, at=DURING)
            did(session, user, item, "favorite", True, at=AFTER)
        opinion(session, user, items[6], DURING, rating=5, like=True, favorite=True)
        opinion(session, user, items[5], DURING, not_interested=True)
    assert lists() == before


@pytest.mark.usefixtures("fixed_split")
@pytest.mark.parametrize("mistake", ["cutoff", "events"])
def test_a_leak_stops_the_evaluation(
    session: Session, monkeypatch: pytest.MonkeyPatch, mistake: str
) -> None:
    user, item = learner(session, LONG_AGO), old_content(session, "Item")
    did(session, user, item, "complete", 1.0, at=DURING)
    load = dataset.load

    def leaking(db: Session, cutoff: datetime) -> Dataset:
        data = load(db, CUTOFF)
        if mistake == "events":  # the date looks right, the content is not
            object.__setattr__(data, "cutoff", cutoff)
        return data

    monkeypatch.setattr(dataset, "load", leaking)
    run = ask(session, save(session))
    with pytest.raises(evaluation.FutureLeak):
        evaluation.execute(session, run.id)
    session.refresh(run)
    assert (run.status, run.data) == ("failed", None)
    assert "later activity" in (run.error or "")
    assert evaluation.results(session, run.id) == []


# The lists


@pytest.mark.usefixtures("fixed_split")
def test_hidden_contents_and_levels(session: Session) -> None:
    easy, done, refused, hard, target = (
        old_content(session, name, level=level)
        for name, level in (
            ("easy", Level.BEGINNER),
            ("done", Level.BEGINNER),
            ("refused", Level.BEGINNER),
            ("hard", Level.ADVANCED),
            ("target", Level.INTERMEDIATE),
        )
    )
    user = learner(session, LONG_AGO)
    did(session, user, done, "complete", 1.0, at=BEFORE)
    opinion(session, user, refused, BEFORE, not_interested=True)
    did(session, user, target, "complete", 1.0, at=DURING)
    problem = prepare(session)

    def shown(**options: Any) -> set[str]:
        measured = evaluation.measure(
            problem, Random, Random.params_model(), ListOptions(**options), [5]
        )
        return set(measured.lists[0])

    assert shown() == {str(easy.id), str(target.id)}
    assert shown(level_filter="off") == {str(easy.id), str(target.id), str(hard.id)}
    assert shown(exclude_completed=False) == {str(easy.id), str(target.id), str(done.id)}


def test_the_lists_measured_are_those_learners_get(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    levels = list(Level)
    categories = ("health", "business", "languages")
    items = [
        old_content(session, f"Item {i}", level=levels[i % 3], category=categories[i % 2])
        for i in range(14)
    ]
    users = [learner(session, LONG_AGO) for _ in range(6)]
    for number, user in enumerate(users):
        for item in items[number : number + 4]:
            did(session, user, item, "open", at=BEFORE)
        did(session, user, items[number], "complete", 1.0, at=BEFORE)
        session.add(
            Progress(user_id=user.id, content_id=items[number].id, last_position_s=1, finished=True)
        )
        opinion(session, user, items[-1], BEFORE, not_interested=True)
    run = publish(session, "event_count")
    options = ListOptions.model_validate(session.get_one(AlgorithmConfig, run.config_id).options)
    live = {
        str(user.id): [item.content_id for item in recommendations.for_user(session, user).items]
        for user in users
    }
    assert all(live.values())

    now = datetime.now(UTC)
    for user in users:
        did(session, user, items[-2], "complete", 1.0, at=now + HOUR)
    monkeypatch.setattr(dataset, "boundaries", lambda *_, **__: [now, now + 2 * HOUR])
    problem = prepare(session)
    algorithm = registry.get("event_count")
    measured = evaluation.measure(problem, algorithm, algorithm.params_model(), options, [10])
    assert dict(zip(problem.learners, measured.lists, strict=True)) == live


@pytest.mark.usefixtures("fixed_split")
def test_the_fallback_is_counted(session: Session) -> None:
    items = [old_content(session, f"Item {i}") for i in range(4)]
    user = learner(session, LONG_AGO)
    did(session, user, items[0], "open", at=BEFORE)
    did(session, user, items[1], "complete", 1.0, at=DURING)
    problem = prepare(session)
    algorithm = registry.get("event_count")  # knows one content only

    def rates(options: ListOptions) -> list[float]:
        measured = evaluation.measure(problem, algorithm, algorithm.params_model(), options, [1, 4])
        names = [("fallback_rate", 1), ("fallback_rate", 4), ("fill_rate", 4)]
        return [float(measured.columns[key][0]) for key in names]

    assert rates(ListOptions()) == [0, 1, 1]
    assert rates(ListOptions(fallback="none")) == [0, 0, 0.25]

    # One learner: one content of four in a list of one, then all of them.
    measured = evaluation.measure(
        problem, algorithm, algorithm.params_model(), ListOptions(), [1, 4]
    )
    contender = evaluation.Contender("event_count", None, measured)
    summary = evaluation.summarize(problem, [contender], [1, 4], 1)
    coverage = [r.value for r in summary if r.metric == "coverage" and r.learner_group == "all"]
    assert coverage == [0.25, 1]


GUESSES = {"a": 3.0, "b": 3.5}


class Guessing(Random):
    """Predicts the ratings of two contents, and of no other."""

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        return GUESSES.get(content_id)


@pytest.mark.usefixtures("fixed_split")
def test_predicted_ratings_are_compared_with_given_ones(session: Session) -> None:
    item = old_content(session, "Item")
    one, two = learner(session, LONG_AGO), learner(session, LONG_AGO)
    did(session, one, item, "complete", 1.0, at=DURING)
    problem = replace(
        prepare(session),
        ratings={str(one.id): {"a": 4, "b": 2, "c": 5}, str(two.id): {"a": 1}},
    )
    simulated = {**problem.simulated, str(two.id): True}
    problem = replace(problem, simulated=simulated)
    params, options = Random.params_model(), ListOptions()
    guessing = evaluation.measure(problem, Guessing, params, options, [2])
    # Errors -1 and 1.5, "c" cannot be predicted; then 2.
    assert guessing.ratings["mae"] == pytest.approx([1.25, 2])
    assert guessing.ratings["mean_squared"] == pytest.approx([1.625, 4])
    assert guessing.ratings["predicted"] == pytest.approx([2 / 3, 1])
    silent = evaluation.measure(problem, Random, params, options, [2])
    assert silent.ratings == {}

    contenders = [
        evaluation.Contender("random", None, silent),
        evaluation.Contender("guessing", None, guessing),
    ]
    rows = {
        (row.algorithm, row.metric, row.learner_group): row
        for row in evaluation.summarize(problem, contenders, [2], 1)
        if row.metric in ("mae", "rmse", "predicted")
    }
    assert {key for key in rows if key[0] == "random"} == set()
    assert rows["guessing", "mae", "all"].value == pytest.approx((1.25 + 2) / 2)
    assert rows["guessing", "rmse", "all"].value == pytest.approx(((1.625 + 4) / 2) ** 0.5)
    assert rows["guessing", "predicted", "all"].value == pytest.approx((2 / 3 + 1) / 2)
    assert rows["guessing", "mae", "real"].value == 1.25
    assert rows["guessing", "rmse", "simulated"].value == 2
    assert {row.k for row in rows.values()} == {None}
    assert rows["guessing", "mae", "all"].learners == 2
    assert rows["guessing", "mae", "all"].gain is None


# A whole evaluation


@pytest.fixture
def world(session: Session) -> None:
    topics = ("design", "history", "programming")
    categories = ("health", "business", "languages")
    for i in range(12):
        item = add(session, f"Item {i:02}", tags=(topics[i % 3],), category=categories[i % 3])
        item.duration_s = 30
    session.commit()
    simulator.generate(session, learners=60, days=60, seed=1, end=CUTOFF)


def quality(session: Session, run: EvaluationRun) -> list[tuple[Any, ...]]:
    costs = {"fit_s", "latency_p95_ms", "model_mb"}
    return [
        (r.algorithm, r.config_id, r.learner_group, r.metric, r.k, r.value, r.low, r.high, r.gain)
        for r in evaluation.results(session, run.id)
        if r.metric not in costs
    ]


@pytest.mark.usefixtures("world")
def test_the_same_settings_give_the_same_results(client: TestClient, session: Session) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    body = {
        "config_ids": [str(save(session, name).id) for name in ("segment_blend", "time_decay")],
        "data_cutoff": CUTOFF.isoformat(),
    }
    seen = []
    for _ in range(2):
        response = client.post(URL, json=body, headers=headers)
        assert response.status_code == 202, response.text
        asked = response.json()
        assert (asked["status"], asked["results"], asked["note"]) == ("queued", [], None)
        run = session.get_one(EvaluationRun, uuid.UUID(asked["id"]))
        evaluation.execute(session, run.id)
        seen.append(quality(session, run))
    assert seen[0] == seen[1]

    shown = client.get(f"{URL}/{asked['id']}").json()
    assert (shown["status"], shown["error"]) == ("succeeded", None)
    assert [c["algorithm"] for c in shown["configs"]] == ["segment_blend", "time_decay"]
    data = shown["data"]
    assert data["train_end"] == data["start"] < data["end"] < CUTOFF.isoformat()
    assert data["train"]["cutoff"] == data["train_end"]
    assert data["simulated_learners"] == data["learners"] > 5
    assert f"{data['learners']} of the {data['learners']} learners" in shown["note"]

    rows = {
        (r["algorithm"], r["metric"], r["k"]): r
        for r in shown["results"]
        if r["learner_group"] == "all"
    }
    assert {name for name, _, _ in rows} == {
        "unique_learners",
        "random",
        "segment_blend",
        "time_decay",
    }
    for metric in ("precision", "recall", "ndcg", "coverage", "fill_rate", "fallback_rate"):
        for k in (5, 10):
            assert 0 <= rows["random", metric, k]["value"] <= 1
    ndcg = rows["segment_blend", "ndcg", 10]
    assert ndcg["low"] <= ndcg["value"] <= ndcg["high"]
    difference = ndcg["value"] - rows["unique_learners", "ndcg", 10]["value"]
    assert ndcg["gain"] == pytest.approx(difference, abs=1e-5)
    assert rows["unique_learners", "ndcg", 10]["gain"] is None
    assert rows["random", "fit_s", None]["learners"] is None
    # None of them predicts a rating.
    assert not {metric for _, metric, _ in rows} & {"mae", "rmse", "predicted"}
    assert data["ratings"] > 0
    assert {r["learner_group"] for r in shown["results"]} == {"all", "simulated"}


@pytest.mark.usefixtures("world")
def test_the_test_part_opens_once(client: TestClient, session: Session) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    first, second = save(session), save(session, seed=2)

    def start(part: str, *chosen: AlgorithmConfig) -> Any:
        body = {"config_ids": [str(c.id) for c in chosen], "part": part}
        body["data_cutoff"] = CUTOFF.isoformat()
        return client.post(URL, json=body, headers=headers)

    failed = start("test", first)
    session.execute(update(EvaluationRun).values(status="failed", error="x"))
    session.commit()
    assert failed.status_code == 202
    again = start("test", first)  # nothing was seen: allowed
    assert again.status_code == 202
    busy = start("validation", second)
    assert (busy.status_code, "not finished" in busy.text) == (409, True)
    evaluation.execute(session, uuid.UUID(again.json()["id"]))

    refused = start("test", first, second)
    assert refused.status_code == 409
    assert "random v1." in refused.json()["error"]["message"]
    assert "random v2" not in refused.text
    assert start("validation", first).status_code == 202


def test_invalid_requests(client: TestClient, session: Session) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    config = str(save(session).id)
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    invalid: list[dict[str, Any]] = [
        {"config_ids": []},
        {"config_ids": [config] * 21},
        {"part": "train"},
        {"split": "80/10/10"},
        {"k": [0]},
        {"k": [51]},
        {"k": []},
        {"seed": -1},
        {"data_cutoff": tomorrow},
        {"data_cutoff": "2026-01-01T00:00:00"},
        {"nope": 1},
    ]
    for wrong in invalid:
        response = client.post(URL, json={"config_ids": [config], **wrong}, headers=headers)
        assert response.status_code == 422, wrong
    unknown = {"config_ids": [config, str(uuid.uuid4())]}
    assert client.post(URL, json=unknown, headers=headers).status_code == 404
    assert client.get(f"{URL}/{uuid.uuid4()}").status_code == 404
    assert session.scalar(select(func.count()).select_from(EvaluationRun)) == 0
    assert get_training_queue().job_ids == []


def test_an_evaluation_stays_when_its_author_leaves(session: Session) -> None:
    run = ask(session, save(session))
    session.execute(delete(User).where(User.id == run.created_by))
    session.commit()
    session.refresh(run)
    assert run.created_by is None


def test_without_enough_activity_the_reason_is_given(session: Session) -> None:
    run = ask(session, save(session))
    with pytest.raises(runs.Explained):
        evaluation.execute(session, run.id)
    session.refresh(run)
    assert (run.status, run.error) == ("failed", "Not enough activity to cut it in three parts.")


@pytest.mark.usefixtures("fixed_split")
def test_a_failing_algorithm_is_named(session: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    user, item = learner(session, LONG_AGO), old_content(session, "Item")
    did(session, user, item, "complete", 1.0, at=DURING)

    def fit(*_: object) -> None:
        raise ValueError("the matrix is empty")

    run = ask(session, save(session, "time_decay"))
    monkeypatch.setattr(registry.get("time_decay"), "fit", fit)
    with pytest.raises(runs.Explained):
        evaluation.execute(session, run.id)
    session.refresh(run)
    assert run.error == "time_decay v1: ValueError: the matrix is empty"


@pytest.mark.usefixtures("fixed_split")
def test_only_a_dead_evaluation_is_declared_interrupted(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    user, item = learner(session, LONG_AGO), old_content(session, "Item")
    did(session, user, item, "complete", 1.0, at=DURING)
    run = ask(session, save(session))
    assert get_training_queue().job_ids == [str(run.id)]
    # Its job is lost, then queued again.
    get_training_queue().empty()  # type: ignore[no-untyped-call]
    evaluation.maintain(session, run.created_at + timedelta(minutes=2))
    assert get_training_queue().job_ids == [str(run.id)]

    measure = evaluation.measure

    def during(*arguments: Any) -> evaluation.Measured:
        monkeypatch.setattr(evaluation, "measure", measure)  # once
        with runs.alive(get_engine(), run.id):
            evaluation.maintain(session)
            session.refresh(run)
            assert run.status == "running"
        evaluation.maintain(session)  # its process is gone
        return measure(*arguments)

    monkeypatch.setattr(evaluation, "measure", during)
    evaluation.execute(session, run.id)
    session.refresh(run)
    assert (run.status, run.error) == ("failed", runs.INTERRUPTED)
    # It cannot come back, nor leave numbers behind.
    assert session.scalar(select(func.count()).select_from(EvaluationResult)) == 0


@pytest.mark.usefixtures("registered", "world")
def test_a_new_algorithm_needs_nothing_else(session: Session) -> None:
    registry.register(Shortest)
    run = ask(session, save(session, "shortest_title"))
    evaluation.execute(session, run.id)
    assert "shortest_title" in {row.algorithm for row in evaluation.results(session, run.id)}
