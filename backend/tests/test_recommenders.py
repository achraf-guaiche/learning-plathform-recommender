from datetime import UTC, datetime
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field
from scipy.sparse import csr_array
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.models import AlgorithmConfig, EventType, Level, Role
from app.recommenders import artifact, registry
from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import EVENT_TYPES, Dataset, Events, Item
from app.services import configs
from tests.test_roles import log_in, make_user

ALGORITHMS = "/api/v1/admin/algorithms"
CONFIGS = "/api/v1/admin/configs"


def small_dataset(users: int = 12, items: int = 8) -> Dataset:
    """Without a database: enough for any algorithm to train on."""
    rng = np.random.default_rng(0)
    shape = (users, items)

    def matrix(low: float, high: float, density: float = 0.4) -> csr_array:
        values = np.round(rng.uniform(low, high, shape), 2).astype(np.float32)
        return csr_array(np.where(rng.random(shape) < density, values, 0))

    # Several types over 40 days, so that every algorithm has something to learn from.
    cutoff = datetime(2026, 12, 1, tzinfo=UTC)
    pairs = np.argwhere(rng.random((*shape, 6)) < 0.5)
    count = len(pairs)
    codes = [
        EVENT_TYPES.index(EventType.OPEN),
        EVENT_TYPES.index(EventType.OPEN),
        EVENT_TYPES.index(EventType.PLAY),
        EVENT_TYPES.index(EventType.COMPLETE),
        EVENT_TYPES.index(EventType.IMPRESSION),
        EVENT_TYPES.index(EventType.CLICK),
    ]
    ages = np.sort(rng.uniform(0.1, 40, count))[::-1]
    return Dataset(
        cutoff=cutoff,
        user_ids=[f"u{i:02}" for i in range(users)],
        interests=[("design",) if i % 2 else ("programming", "design") for i in range(users)],
        simulated=np.ones(users, dtype=np.bool_),
        items=[
            Item(
                id=f"c{i:02}",
                type="video",
                title=f"Title {i}",
                description="About loops and colors",
                transcript="",
                level=list(Level)[i % 3],
                language="en",
                category="computer-science" if i % 2 else "arts-and-humanities",
                tags=("design",) if i % 2 else ("programming",),
                duration_s=60,
                published_at=datetime(2026, 11, 1 + i, tzinfo=UTC),
            )
            for i in range(items)
        ],
        events=Events(
            user=pairs[:, 0].astype(np.int32),
            item=pairs[:, 1].astype(np.int32),
            type=np.array(codes, dtype=np.int8)[pairs[:, 2]],
            value=np.full(count, np.nan, dtype=np.float32),
            at=(cutoff.timestamp() * 1_000_000 - ages * 86_400_000_000).astype(np.int64),
        ),
        completion=matrix(0.1, 1),
        ratings=csr_array(np.ceil(matrix(0.1, 5).toarray())),
        likes=matrix(1, 1, 0.2),
        favorites=matrix(1, 1, 0.2),
        not_interested=matrix(1, 1, 0.1),
    )


# The contract: every registered algorithm goes through this, new ones included.


@pytest.mark.parametrize("algorithm", registry.all_algorithms(), ids=lambda a: a.name)
def test_every_algorithm_respects_the_contract(algorithm: type[Recommender]) -> None:
    data = small_dataset()
    params = algorithm.params_model()
    model, again = algorithm(), algorithm()
    model.fit(data, params)
    again.fit(small_dataset(), params)
    restored = artifact.load(artifact.dump(model))
    assert type(restored) is algorithm
    assert model.recommend(data.user_ids[0], 5)  # or nothing below is checked
    for user in [*data.user_ids, "unknown"]:
        ranked = model.recommend(user, 5)
        ids = [item.content_id for item in ranked]
        assert len(ids) == len(set(ids)) <= 5
        assert set(ids) <= set(data.item_ids)
        assert all(np.isfinite(item.score) for item in ranked)
        assert ranked == sorted(ranked, key=lambda s: (-s.score, s.content_id))
        assert model.recommend(user, 5) == ranked == again.recommend(user, 5)
        assert restored.recommend(user, 5) == ranked
        assert model.recommend(user, 3) == ranked[:3]
        assert model.recommend(user, 0) == []
        for item in ranked:
            assert model.explain(user, item.content_id)
            rating = model.predict_rating(user, item.content_id)
            assert rating is None or 1 <= rating <= 5


@pytest.mark.parametrize("algorithm", registry.all_algorithms(), ids=lambda a: a.name)
def test_every_algorithm_survives_an_empty_platform(algorithm: type[Recommender]) -> None:
    model = algorithm()
    model.fit(small_dataset(users=0, items=0), algorithm.params_model())
    assert artifact.load(artifact.dump(model)).recommend("unknown", 5) == []


# Random


def test_random_is_uniform_and_depends_on_the_seed() -> None:
    algorithm = registry.get("random")
    data = small_dataset(users=2000)
    model, other = algorithm(), algorithm()
    model.fit(data, algorithm.params_model())
    other.fit(data, algorithm.params_model.model_validate({"seed": 1}))
    first = [model.recommend(user, 1)[0].content_id for user in data.user_ids]
    counts = [first.count(content) for content in data.item_ids]
    assert sum(counts) == 2000
    assert all(180 <= count <= 320 for count in counts)  # 250 expected
    assert first != [other.recommend(user, 1)[0].content_id for user in data.user_ids]


def test_best_breaks_ties_and_leaves_out_missing_scores() -> None:
    ids = ["b", "a", "d", "c"]
    assert best(ids, np.array([1, 1, np.nan, 2.0]), 5) == [
        Scored("c", 2),
        Scored("a", 1),
        Scored("b", 1),
    ]


def test_best_is_the_start_of_the_full_order() -> None:
    rng = np.random.default_rng(0)
    ids = [f"c{i:03}" for i in rng.permutation(300)]
    scores = rng.integers(0, 20, 300).astype(float)  # many ties
    scores[::7] = np.nan
    known = [Scored(i, s) for i, s in zip(ids, scores, strict=True) if not np.isnan(s)]
    order = sorted(known, key=lambda s: (-s.score, s.content_id))
    for n in (0, 1, 10, 100, 300, 1000):
        assert best(ids, scores, n) == order[:n]


# Registry


@pytest.fixture
def registered(monkeypatch: pytest.MonkeyPatch) -> None:
    registry.all_algorithms()
    monkeypatch.setattr(registry, "_registered", dict(registry._registered))


class ShortParams(Params):
    weight: float = Field(1.0, ge=0, le=10, description="A weight.")


class Shortest(Recommender):
    """All that a new algorithm needs."""

    name = "shortest_title"
    family = "test"
    label = "Shortest title"
    description = "For the tests."
    params_model = ShortParams

    def fit(self, data: Dataset, params: ShortParams) -> None:
        self.ids = data.item_ids
        self.scores = np.array([-params.weight * len(item.title) for item in data.items])

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        return best(self.ids, self.scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        return "Short title"

    def get_state(self) -> State:
        return {"ids": np.array(self.ids, dtype=str), "scores": self.scores}

    def set_state(self, state: State) -> None:
        self.ids, self.scores = state["ids"].tolist(), state["scores"]


def test_one_class_is_enough(client: TestClient, session: Session, registered: None) -> None:
    registry.register(Shortest)
    test_every_algorithm_respects_the_contract(Shortest)
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    assert "shortest_title" in [a["name"] for a in client.get(ALGORITHMS).json()]
    body = {"algorithm": "shortest_title", "params": {"weight": 2}}
    assert client.post(CONFIGS, json=body, headers=headers).json()["params"] == {"weight": 2}


def params_of(**fields: Any) -> type[BaseModel]:
    namespace = {"__annotations__": {name: type_ for name, (type_, _) in fields.items()}}
    return type("Bad", (Params,), namespace | {name: field for name, (_, field) in fields.items()})


@pytest.mark.parametrize(
    ("change", "problem"),
    [
        ({"name": "random"}, "already used"),
        ({"name": "Not A Slug"}, "lower case"),
        ({"label": ""}, "label is missing"),
        ({"params_model": params_of(k=(int, Field(ge=1, le=2, description="K")))}, "no default"),
        ({"params_model": params_of(k=(int, Field(1, ge=1, le=2)))}, "k has no description"),
        ({"params_model": params_of(k=(int, Field(1, ge=1, description="K")))}, "k has no range"),
        ({"recommend": Recommender.recommend}, None),
    ],
)
def test_mistakes_in_an_algorithm_are_refused(
    registered: None, change: dict[str, Any], problem: str | None
) -> None:
    wrong = type("Wrong", (Shortest,), change)
    with pytest.raises(registry.InvalidAlgorithm, match=problem or "recommend"):
        registry.register(wrong)
    assert wrong not in registry.all_algorithms()


def test_a_default_outside_its_range_is_refused(registered: None) -> None:
    model = params_of(k=(int, Field(9, ge=1, le=2, description="K")))
    with pytest.raises(ValueError, match="less than or equal to 2"):
        registry.register(type("Wrong", (Shortest,), {"params_model": model}))


# Saved models


def test_unsafe_or_damaged_files_are_refused(registered: None) -> None:
    registry.register(Shortest)
    model = Shortest()
    model.fit(small_dataset(), ShortParams())
    good = artifact.dump(model)
    unknown = good.replace(b"__algorithm__", b"__algorithmX_")
    for data in (b"", b"hello", good[: len(good) // 2], unknown):
        with pytest.raises(artifact.InvalidArtifact):
            artifact.load(data)
    # An object array is what could carry code.
    model.ids = [object()]  # type: ignore[list-item]
    model.get_state = lambda: {"ids": np.array(model.ids, dtype=object)}  # type: ignore[method-assign]
    with pytest.raises(artifact.InvalidArtifact, match="ids"):
        artifact.dump(model)
    registry._registered.pop("shortest_title")
    with pytest.raises(registry.UnknownAlgorithm):
        artifact.load(good)


# API


def test_algorithms_are_listed_with_their_settings(client: TestClient, session: Session) -> None:
    log_in(client, session, make_user(session, Role.DEVELOPER))
    listed = {a["name"]: a for a in client.get(ALGORITHMS).json()}
    assert listed["random"]["label"] == "Random"
    seed = listed["random"]["params_schema"]["properties"]["seed"]
    assert (seed["default"], seed["minimum"], seed["type"]) == (42, 0, "integer")
    assert seed["description"]


def test_versions_are_numbered_and_complete(client: TestClient, session: Session) -> None:
    user = make_user(session, Role.DEVELOPER)
    headers = log_in(client, session, user)
    first = client.post(CONFIGS, json={"algorithm": "random"}, headers=headers)
    assert first.status_code == 201, first.text
    assert first.json()["params"] == {"seed": 42}  # the default is written down
    body = {"algorithm": "random", "params": {"seed": 7}}
    second = client.post(CONFIGS, json=body, headers=headers).json()
    assert (first.json()["version"], second["version"], second["status"]) == (1, 2, "draft")
    assert {c.created_by for c in session.scalars(select(AlgorithmConfig))} == {user.id}


@pytest.mark.parametrize(
    ("body", "field"),
    [
        ({"algorithm": "nope"}, "body.algorithm"),
        ({"algorithm": "random", "params": {"seed": -1}}, "body.params.seed"),
        ({"algorithm": "random", "params": {"seed": "x"}}, "body.params.seed"),
        ({"algorithm": "random", "params": {"sead": 1}}, "body.params.sead"),
        ({"params": {}}, "body.algorithm"),
    ],
)
def test_invalid_settings_name_the_field(
    client: TestClient, session: Session, body: dict[str, Any], field: str
) -> None:
    headers = log_in(client, session, make_user(session, Role.DEVELOPER))
    response = client.post(CONFIGS, json=body, headers=headers)
    assert response.status_code == 422
    assert [f["field"] for f in response.json()["error"]["fields"]] == [field]
    assert session.scalars(select(AlgorithmConfig)).all() == []


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE algorithm_configs SET params = '{\"seed\": 1}'",
        "UPDATE algorithm_configs SET version = 9",
        "UPDATE algorithm_configs SET options = '{}'",
        "UPDATE algorithm_configs SET created_by = gen_random_uuid()",
        "DELETE FROM algorithm_configs",
        "TRUNCATE algorithm_configs CASCADE",
    ],
)
def test_a_saved_version_cannot_be_changed(session: Session, statement: str) -> None:
    configs.save(session, "random", {}, make_user(session, Role.DEVELOPER).id)
    with pytest.raises(DBAPIError, match="cannot be changed"):
        session.connection().exec_driver_sql(statement)


def test_only_the_status_and_a_deleted_author_change(session: Session) -> None:
    user = make_user(session, Role.DEVELOPER)
    config = configs.save(session, "random", {}, user.id)
    session.execute(text("UPDATE algorithm_configs SET status = 'live'"))
    session.delete(user)
    session.commit()
    session.refresh(config)
    assert (config.status, config.created_by, config.params) == ("live", None, {"seed": 42})
