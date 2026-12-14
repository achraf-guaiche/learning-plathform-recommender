from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.sparse import csr_array

from app.models import EventType
from app.recommenders import artifact, registry
from app.recommenders.dataset import EVENT_TYPES, Dataset, Events
from tests.test_recommenders import small_dataset

# Laboratory 3 of chapter 4: who used what, among 8 people.
COURSE = {"A": "1234", "B": "123456", "C": "12", "D": "78"}
Use = tuple[str, str, EventType, float, float]  # who, what, how, value, days before the cutoff


def world(uses: list[Use], **matrices: dict[tuple[str, str], float]) -> Dataset:
    users = sorted({use[0] for use in uses})
    items = sorted({use[1] for use in uses})
    data = small_dataset(len(users), len(items))
    uses = sorted(uses, key=lambda use: -use[4])
    types: list[EventType] = list(EVENT_TYPES)
    end = data.cutoff.timestamp() * 1_000_000

    def matrix(name: str) -> csr_array:
        values = np.zeros(data.shape, dtype=np.float32)
        for (user, item), value in matrices.get(name, {}).items():
            values[users.index(user), items.index(item)] = value
        return csr_array(values)

    return replace(
        data,
        user_ids=users,
        items=[replace(i, id=id_, title=id_) for i, id_ in zip(data.items, items, strict=True)],
        events=Events(
            user=np.array([users.index(use[0]) for use in uses], dtype=np.int32),
            item=np.array([items.index(use[1]) for use in uses], dtype=np.int32),
            type=np.array([types.index(use[2]) for use in uses], dtype=np.int8),
            value=np.array([use[3] for use in uses], dtype=np.float32),
            at=np.array([end - use[4] * 86_400_000_000 for use in uses], dtype=np.int64),
        ),
        **{n: matrix(n) for n in ("ratings", "likes", "favorites", "not_interested")},
    )


def opened(table: dict[str, str], days: float = 1) -> list[Use]:
    """For each content, the people who opened it."""
    return [(p, i, EventType.OPEN, np.nan, days) for i, people in table.items() for p in people]


def fitted(name: str, data: Dataset, **params: Any) -> Any:
    algorithm = registry.get(name)
    model = algorithm()
    model.fit(data, algorithm.params_model.model_validate(params))
    return model


def scores(model: Any, user: str) -> dict[str, float]:
    return {s.content_id: s.score for s in model.recommend(user, 100)}


# Someone who only used A: the score of each content is its similarity with A.


@pytest.mark.parametrize(
    ("name", "params", "expected"),
    [
        ("co_occurrence", {}, {"B": 4, "C": 2}),
        ("implicit_similarity", {}, {"B": 0.816497, "C": 0.707107}),
        ("implicit_similarity", {"similarity": "jaccard"}, {"B": 2 / 3, "C": 1 / 2}),
        ("implicit_similarity", {"similarity": "lift"}, {"B": 4 / 3, "C": 2}),
    ],
)
def test_values_of_the_course(
    name: str, params: dict[str, Any], expected: dict[str, float]
) -> None:
    """Chapter 4, TP 4. D shares nobody with A, so it has no score."""
    model = fitted(name, world(opened(COURSE)), **params)
    # 4 used A and B. Without B in their history, only A speaks, and the counts do not change.
    row = model.user_ids.index("4")
    model.history.data[model.history.indptr[row] : model.history.indptr[row + 1]] = [1, 0]
    past = model._past("4")[1]
    assert [model.content_ids[i] for i in past] == ["A"]
    shared = (model._learners[past] @ model.used).toarray()[0].astype(float)
    related = model._related(shared, np.repeat(past, 4), np.arange(4))
    found = dict(zip(model.content_ids, related, strict=True))
    assert found == pytest.approx({"A": found["A"], "D": 0} | expected, abs=1e-6)
    assert scores(model, "4") == pytest.approx({"C": expected["C"]}, abs=1e-6)


@pytest.mark.parametrize("similarity", ["count", "cosine", "jaccard", "lift"])
@pytest.mark.parametrize("min_shared", [1, 3])
def test_scores_are_the_sum_over_the_history(similarity: str, min_shared: int) -> None:
    """Against the formulas of the course, pair by pair."""
    rng = np.random.default_rng(5)
    table = {f"c{i:02}": {f"u{u:02}" for u in range(30) if rng.random() < 0.3} for i in range(15)}
    uses = [(p, i, EventType.OPEN, np.nan, 1.0) for i, people in table.items() for p in people]
    data = world(uses)
    params: dict[str, Any] = {"min_shared": min_shared}
    if similarity == "count":
        model = fitted("co_occurrence", data, **params)
    else:
        model = fitted("implicit_similarity", data, similarity=similarity, **params)

    def related(one: str, other: str) -> float:
        a, b = table[one], table[other]
        both = len(a & b)
        if both < min_shared:
            return 0
        values: dict[str, float] = {
            "count": both,
            "cosine": both / (len(a) * len(b)) ** 0.5,
            "jaccard": both / len(a | b),
            "lift": (both / 30) / ((len(a) / 30) * (len(b) / 30)),
        }
        return values[similarity]

    assert len(data.user_ids) == 30
    for user in data.user_ids:
        mine = [item for item in table if user in table[item]]
        expected = {
            item: total
            for item in table
            if item not in mine and (total := sum(related(past, item) for past in mine)) > 0
        }
        assert scores(model, user) == pytest.approx(expected)
        for item in expected:
            closest = max(mine, key=lambda past, item=item: round(related(past, item), 12))  # type: ignore[misc]
            assert model.explain(user, item) == f"Often used with “{closest}”"


def test_too_few_learners_relate_nothing() -> None:
    """One person is enough for a very high lift."""
    table = {"A": "12345678", "B": "1234567", "Rare": "19", "Also rare": "9"}
    data = world(opened(table))
    alone = fitted("implicit_similarity", data, similarity="lift", min_shared=1)
    assert alone.recommend("8", 1)[0].content_id == "B"
    assert next(iter(scores(alone, "1"))) == "Also rare"
    assert scores(fitted("implicit_similarity", data, similarity="lift"), "1") == {}


def test_only_the_window_is_compared_but_everything_is_remembered() -> None:
    old = opened({"Old": "123", "Older friend": "12"}, days=40)
    recent = opened({"Old": "45", "New": "45"}, days=10)
    data = world(old + recent)
    month, always = (fitted("co_occurrence", data, days=days) for days in (30, 50))
    # 3 used Old 40 days ago: those of this month tell what goes with it.
    assert scores(month, "3") == {"New": 2}
    assert scores(always, "3") == {"New": 2, "Older friend": 2}
    # Already used, even long ago: never suggested again.
    assert "Old" not in scores(month, "1")
    exactly = fitted("co_occurrence", data, days=10)
    assert scores(exactly, "3") == {}


def test_what_counts_as_used() -> None:
    both = opened({"X": "12", "Y": "12"})
    for type_, value, counts in (
        (EventType.PLAY, np.nan, True),
        (EventType.FAVORITE, 1.0, True),
        (EventType.FAVORITE, 0.0, False),  # removed from favorites
        (EventType.IMPRESSION, np.nan, False),
        (EventType.DISLIKE, 1.0, False),
    ):
        model = fitted("co_occurrence", world([*both, ("3", "X", type_, value, 1.0)]))
        assert scores(model, "3") == ({"Y": 2} if counts else {}), type_
    # Ten times is the same as once.
    often = [*both, *opened({"X": "1112"}), *opened({"X": "3"})]
    assert scores(fitted("co_occurrence", world(often)), "3") == {"Y": 2}


@pytest.mark.parametrize(
    "rejection",
    [
        {"ratings": {("3", "X"): 2}},
        {"likes": {("3", "X"): -1}},
        {"not_interested": {("3", "X"): 1}},
    ],
)
def test_what_was_rejected_does_not_speak(rejection: dict[str, Any]) -> None:
    uses = opened({"X": "123", "Near X": "12", "Z": "345", "Near Z": "45"})
    assert scores(fitted("co_occurrence", world(uses)), "3") == {"Near X": 2, "Near Z": 2}
    model = fitted("co_occurrence", world(uses, **rejection))
    assert scores(model, "3") == {"Near Z": 2}  # nor is X suggested again
    assert model.explain("3", "Near Z") == "Often used with “Z”"


@pytest.mark.parametrize(
    ("name", "params"),
    [
        ("co_occurrence", {"days": 5, "min_shared": 1}),
        ("implicit_similarity", {"similarity": "lift", "min_shared": 1}),
    ],
)
def test_a_saved_model_keeps_its_settings(name: str, params: dict[str, Any]) -> None:
    data = world([*opened(COURSE), *opened({"E": "15"}, days=1), *opened({"F": "125"}, days=9)])
    model = fitted(name, data, **params)
    restored = artifact.load(artifact.dump(model))
    for user in data.user_ids:
        assert restored.recommend(user, 9) == model.recommend(user, 9)
    default = fitted(name, data)
    assert any(scores(restored, user) != scores(default, user) for user in data.user_ids)


def test_unknown_learners_have_no_list() -> None:
    model = fitted("co_occurrence", world(opened(COURSE)))
    assert model.recommend("unknown", 5) == []


@pytest.mark.parametrize(
    ("name", "wrong"),
    [
        ("co_occurrence", {"days": 0}),
        ("co_occurrence", {"min_shared": 0}),
        ("implicit_similarity", {"similarity": "euclid"}),
    ],
)
def test_invalid_settings(name: str, wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        registry.get(name).params_model.model_validate(wrong)
