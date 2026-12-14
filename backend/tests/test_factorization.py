import itertools
from dataclasses import replace
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError
from scipy.sparse import csr_array

from app.models import EventType
from app.recommenders import artifact, registry
from app.recommenders.algorithms import factorization
from app.recommenders.algorithms.factorization import (
    Factors,
    Observed,
    days_used,
    descend,
    learn_biases,
    rmse,
    solve,
    waves,
)
from app.recommenders.base import CannotLearn
from app.recommenders.dataset import Dataset
from app.services import runs
from tests.test_co_occurrence import world as use_world
from tests.test_neighbors import STREAM, Table, fitted, scores, world
from tests.test_recommenders import small_dataset

NAMES = ["bias_only", "truncated_svd", "sgd_factorization", "explicit_als"]


def observed(rows: list[tuple[int, int, float]]) -> Observed:
    u, i, r = zip(*rows, strict=True)
    return Observed(np.array(u, np.int32), np.array(i, np.int32), np.array(r, np.float64))


def synthetic(seed: int = 42, learners: int = 80, contents: int = 60) -> Dataset:
    """Of the program of the course: three real factors, biases and noise."""
    rng = np.random.default_rng(seed)
    p, q = rng.normal(0, 0.65, (learners, 3)), rng.normal(0, 0.65, (contents, 3))
    bu, bi = rng.normal(0, 0.25, learners), rng.normal(0, 0.25, contents)
    values = np.zeros((learners, contents), dtype=np.float32)
    for u in range(learners):
        for i in rng.choice(contents, 20, replace=False):
            rating = 3.4 + bu[u] + bi[i] + p[u] @ q[i] + rng.normal(0, 0.15)
            values[u, i] = np.clip(np.round(rating * 2) / 2, 1, 5)
    base = small_dataset(1, 1)
    return replace(
        base,
        user_ids=[f"u{u:02}" for u in range(learners)],
        interests=[()] * learners,
        items=[replace(base.items[0], id=f"c{i:02}") for i in range(contents)],
        ratings=csr_array(values),
    )


# Values of the course


def by_hand() -> Factors:
    """Section 4."""
    return Factors(
        mean=np.array(3.5),
        learner_bias=np.array([0.1]),
        content_bias=np.array([-0.2]),
        learners=np.array([[0.4, -0.1]]),
        contents=np.array([[0.5, 0.3]]),
    )


def test_one_step_gives_the_values_of_the_course() -> None:
    """Sections 4 and 9."""
    found, one = by_hand(), observed([(0, 0, 5)])
    assert found.predict(one.learner, one.content) == pytest.approx([3.57])
    descend(found, one, rate=0.05, regularization=0.1)
    assert found.learner_bias == pytest.approx([0.171])
    assert found.content_bias == pytest.approx([-0.1275])
    assert found.learners[0] == pytest.approx([0.43375, -0.07805])
    assert found.contents[0] == pytest.approx([0.5261, 0.29135])
    assert found.predict(one.learner, one.content) == pytest.approx([3.7489560075])


def test_the_products_of_the_course() -> None:
    """TP 1."""
    found = Factors(
        mean=np.array(3.0),
        learner_bias=np.array([0, 0.2, -0.1]),
        content_bias=np.array([0.1, -0.2, 0]),
        learners=np.array([[1.0, 0], [0, 1], [1, 1]]),
        contents=np.array([[2.0, 0], [0, 2], [1, 1]]),
    )
    u, i = (grid.ravel().astype(np.int32) for grid in np.indices((3, 3)))
    expected = [5.1, 2.8, 4, 3.3, 5, 4.2, 5, 4.7, 4.9]
    assert found.predict(u, i) == pytest.approx(expected)
    turn = np.array([[0, -1], [1, 0]])
    found.learners, found.contents = found.learners @ turn, found.contents @ turn
    assert found.predict(u, i) == pytest.approx(expected)


# Gradient descent


def test_waves_give_the_same_result_as_one_by_one() -> None:
    rng = np.random.default_rng(1)
    pairs = rng.permutation(np.argwhere(rng.random((30, 20)) < 0.5))
    data = observed([(int(u), int(i), float(rng.integers(1, 6))) for u, i in pairs])
    start = Factors(
        np.array(3.0),
        *(rng.normal(size=n) for n in (30, 20)),
        *(rng.normal(0, 0.1, (n, 4)) for n in (30, 20)),
    )
    fast, slow = start.copy(), start.copy()
    descend(fast, data, 0.05, 0.1)
    # The loop of the course.
    for u, i, rating in zip(data.learner, data.content, data.rating, strict=True):
        p, q = slow.learners[u].copy(), slow.contents[i].copy()
        error = rating - slow.mean - slow.learner_bias[u] - slow.content_bias[i] - p @ q
        slow.learner_bias[u] += 0.05 * (error - 0.1 * slow.learner_bias[u])
        slow.content_bias[i] += 0.05 * (error - 0.1 * slow.content_bias[i])
        slow.learners[u] += 0.05 * (error * q - 0.1 * p)
        slow.contents[i] += 0.05 * (error * p - 0.1 * q)
    for name in ("learner_bias", "content_bias", "learners", "contents"):
        np.testing.assert_allclose(getattr(fast, name), getattr(slow, name), rtol=1e-10)
    assert not np.allclose(fast.learners, start.learners)

    when = np.array(waves(data.learner, data.content, (30, 20)))
    assert when.max() < len(when) / 5  # it is worth it
    for wave in range(when.max() + 1):
        together = when == wave
        for rows in (data.learner[together], data.content[together]):
            assert len(set(rows.tolist())) == len(rows)


def test_factors_are_learned() -> None:
    """Ratings made from factors: they must predict better than biases alone, on ratings unseen."""
    data = synthetic()
    everything = data.ratings.tocoo()
    hidden = np.random.default_rng(0).random(everything.nnz) < 0.2
    rows, columns = everything.coords

    def part(mask: Any) -> csr_array:
        cells = (rows[mask], columns[mask])
        return csr_array((everything.data[mask], cells), shape=data.shape)

    train = replace(data, ratings=part(~hidden))
    later = Observed(
        rows[hidden].astype(np.int32),
        columns[hidden].astype(np.int32),
        everything.data[hidden].astype(np.float64),
    )
    errors = {
        name: rmse(fitted(name, train, **params).factors, later)
        for name, params in (
            ("bias_only", {}),
            ("sgd_factorization", {"epochs": 500, "rate": 0.05}),
            ("explicit_als", {}),
        )
    }
    assert errors["sgd_factorization"] < 0.8 * errors["bias_only"]
    assert errors["explicit_als"] < 0.8 * errors["bias_only"]


def test_the_best_epoch_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    data = synthetic()
    errors = iter([1.0, 0.9, 0.5, 0.6, 0.7, 0.5, 0.1])
    seen: list[Factors] = []

    def measured(found: Factors, _: Observed) -> float:
        seen.append(found.copy())
        return next(errors)

    monkeypatch.setattr(factorization, "rmse", measured)
    model = fitted("sgd_factorization", data, patience=3)
    # 0.5 again is not progress: stopped before the last one, and back to the third.
    assert len(seen) == 6
    np.testing.assert_array_equal(model.factors.learners, seen[2].learners)
    np.testing.assert_array_equal(model.factors.content_bias, seen[2].content_bias)


def test_without_validation_every_epoch_is_done(monkeypatch: pytest.MonkeyPatch) -> None:
    done: list[Observed] = []
    real = descend

    def counted(found: Factors, data: Observed, rate: float, regularization: float) -> None:
        done.append(data)
        real(found, data, rate, regularization)

    monkeypatch.setattr(factorization, "descend", counted)
    fitted("sgd_factorization", synthetic(), epochs=12, patience=1, validation_share=0)
    assert [len(data.rating) for data in done] == [1600] * 12
    done.clear()
    fitted("sgd_factorization", synthetic(), epochs=2)
    assert [len(data.rating) for data in done] == [1440] * 2
    done.clear()
    fitted("sgd_factorization", STREAM, epochs=30)  # 24 ratings: too few to keep some aside
    assert [len(data.rating) for data in done] == [24] * 30


def test_random_numbers_do_not_speak() -> None:
    """Ten contents and ten learners have one rating. When it is kept aside, nothing is learned."""
    data = synthetic()
    ratings = data.ratings.toarray()
    ratings[:, 50:] = 0
    ratings[:10, 50:] = np.eye(10) * 5
    ratings[70:, :50] = 0
    ratings[70:, :10] = np.eye(10) * 5
    data = replace(data, ratings=csr_array(ratings))
    model = fitted("sgd_factorization", data, epochs=1, validation_share=0.5)
    for factors, bias in (
        (model.factors.contents[50:], model.factors.content_bias[50:]),
        (model.factors.learners[70:], model.factors.learner_bias[70:]),
    ):
        unseen = bias == 0  # never corrected: the only rating was kept aside
        assert unseen.any()
        assert not factors[unseen].any()
        assert factors[~unseen].all()


def test_the_seed_decides() -> None:
    data = synthetic()
    one, same, other = (
        fitted("sgd_factorization", data, epochs=3, seed=seed) for seed in (1, 1, 2)
    )
    assert artifact.dump(one) == artifact.dump(same)
    assert not np.allclose(one.factors.learners, other.factors.learners)


def test_a_rate_too_high_is_explained() -> None:
    with pytest.raises(CannotLearn, match="lower rate") as raised:
        fitted("sgd_factorization", synthetic(), rate=1, factors=32)
    assert runs.describe(raised.value) == str(raised.value)


# Biases


@pytest.mark.parametrize("regularization", [0, 0.05, 1])
def test_biases_are_the_best_possible(regularization: float) -> None:
    """At the minimum of the cost of the course (section 7), every gradient is 0."""
    data = observed(
        [(u, i, float(r)) for u, i, r in [(0, 0, 5), (0, 1, 3), (1, 0, 4), (1, 2, 1), (2, 1, 2)]]
    )
    found = learn_biases(data, (3, 3), regularization)
    assert found.mean == pytest.approx(3)
    error = data.rating - found.predict(data.learner, data.content)
    for rows, bias in (
        (data.learner, found.learner_bias),
        (data.content, found.content_bias),
    ):
        gradient = np.bincount(rows, error - regularization * bias[rows])
        assert gradient == pytest.approx([0, 0, 0], abs=1e-8)


def test_biases_remove_the_generosity_of_learners() -> None:
    table: Table = {
        "generous": {"a": 5, "b": 5, "c": 4},
        "severe": {"a": 2, "d": 3},
        "me": {"b": 3},
    }
    found = scores(fitted("bias_only", table, regularization=0), "me")
    # Both c and d: one rating. 4 from someone generous is worth less than 3 from someone severe.
    assert found["d"] > found["a"] > found["c"]


# Truncated SVD


@pytest.mark.parametrize("k", [1, 2, 5, 6])
def test_svd_is_the_best_summary(k: int) -> None:
    """Section 6: the closest matrix of rank k, where a missing rating is 0."""
    data = world(STREAM)
    model = fitted("truncated_svd", data, k=k)
    full = data.ratings.toarray()
    rebuilt = model.factors.learners @ model.factors.contents.T
    values = np.linalg.svd(full, compute_uv=False)
    assert np.linalg.norm(full - rebuilt) == pytest.approx(
        np.sqrt((values[k:] ** 2).sum()), abs=1e-5
    )
    assert np.linalg.matrix_rank(rebuilt, tol=1e-5) == k
    assert model.predict_rating("Yasmine", "Parasite") is None  # not a rating


def test_svd_reads_who_rated_what() -> None:
    """Two groups that never rated the same contents."""
    table = {f"a{n}": {"x": 4.0, "y": 5.0, "z": 4.0} for n in range(4)}
    table |= {f"b{n}": {"p": 4.0, "q": 5.0} for n in range(4)}
    table |= {"me": {"x": 4.0}}
    assert list(scores(fitted("truncated_svd", table, k=2), "me")) == ["y", "z"]


# Alternating least squares


def cost(found: Factors, data: Observed, regularization: float) -> float:
    """Section 7: what both explicit algorithms minimize."""
    error = data.rating - found.predict(data.learner, data.content)
    sizes = (
        (found.learners[data.learner] ** 2).sum()
        + (found.contents[data.content] ** 2).sum()
        + (found.learner_bias[data.learner] ** 2).sum()
        + (found.content_bias[data.content] ** 2).sum()
    )
    return float((error**2).sum() + regularization * sizes) / 2


def test_one_solution_gives_the_value_of_the_course() -> None:
    """Section 12: factors 1 and 2, ratings 1 and 2 without their biases."""
    one = np.zeros(2, np.int32)
    both, factors = np.array([0, 1], np.int32), np.array([[1.0], [2.0]])
    found = solve(one, both, np.array([1.0, 2.0]), factors, 2, 0.5)
    assert found[0] == pytest.approx([5 / 6])
    assert found[1] == [0]  # without any rating, nothing is invented


def test_each_half_epoch_lowers_the_cost_as_much_as_possible(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    costs: list[float] = []
    algorithm = factorization.ExplicitAls
    real = algorithm._epoch

    def watched(
        self: Any, found: Factors, data: Observed, params: Any, rng: np.random.Generator
    ) -> None:
        if not costs:
            costs.append(cost(found, data, params.regularization))
        real(self, found, data, params, rng)
        costs.append(cost(found, data, params.regularization))
        # Contents were solved last: moving any of their numbers is worse.
        for array in (found.content_bias, found.contents):
            for shift in (0.01, -0.01):
                array[3] += shift
                assert cost(found, data, params.regularization) > costs[-1]
                array[3] -= shift

    monkeypatch.setattr(algorithm, "_epoch", watched)
    fitted("explicit_als", synthetic(), epochs=15, patience=100)
    assert len(costs) == 16
    assert all(after <= before + 1e-9 for before, after in itertools.pairwise(costs))
    assert costs[-1] < costs[0] / 2


# Implicit: the matrix of the course, as days of use.
COUNTS = np.array([[3, 1, 0, 0, 0], [2, 0, 1, 0, 0], [0, 0, 0, 4, 1], [0, 1, 0, 2, 3]])


def used(counts: Any, **rejections: Any) -> Dataset:
    uses = [
        (f"u{u}", f"c{i}", EventType.OPEN, np.nan, float(day) + 0.5)
        for u, i in np.argwhere(counts)
        for day in range(counts[u, i])
    ]
    return use_world(uses, **rejections)


def test_implicit_als_gives_the_result_of_the_course(monkeypatch: pytest.MonkeyPatch) -> None:
    """Against its program, which reads every pair, and checks that the cost never rises."""
    seen = []
    real = factorization.solve_implicit

    def watched(mine: Any, other: Any, confidence: Any, *rest: Any) -> Any:
        seen.append(sorted(set(confidence.tolist())))
        return real(mine, other, confidence, *rest)

    monkeypatch.setattr(factorization, "solve_implicit", watched)
    model = fitted("implicit_als", used(COUNTS))
    assert seen == [[11, 21, 31, 41]] * 40

    q = np.random.default_rng(42).normal(0, 0.1, (5, 2))
    z, c, penalty = (COUNTS > 0).astype(float), 1 + 10.0 * COUNTS, 0.1 * np.eye(2)
    costs = []
    for _ in range(20):
        rows = [(q.T @ (c[u, :, None] * q) + penalty, q.T @ (c[u] * z[u])) for u in range(4)]
        p = np.array([np.linalg.solve(*row) for row in rows])
        costs.append((c * (z - p @ q.T) ** 2).sum() + 0.1 * ((p**2).sum() + (q**2).sum()))
        rows = [(p.T @ (c[:, i, None] * p) + penalty, p.T @ (c[:, i] * z[:, i])) for i in range(5)]
        q = np.array([np.linalg.solve(*row) for row in rows])
        costs.append((c * (z - p @ q.T) ** 2).sum() + 0.1 * ((p**2).sum() + (q**2).sum()))
    assert all(after <= before + 1e-9 for before, after in itertools.pairwise(costs))
    np.testing.assert_allclose(model.factors.learners, p, rtol=1e-8)
    np.testing.assert_allclose(model.factors.contents, q, rtol=1e-8)


def test_use_is_counted_in_days() -> None:
    uses = [
        ("a", "pdf", EventType.PDF_VIEW, 1.0, 3.1),  # three pages, one day
        ("a", "pdf", EventType.PDF_VIEW, 2.0, 3.1),
        ("a", "pdf", EventType.PDF_VIEW, 3.0, 3.1),
        ("a", "video", EventType.PLAY, np.nan, 5.0),
        ("a", "video", EventType.PLAY, np.nan, 2.0),
        ("b", "video", EventType.FAVORITE, 0.0, 2.0),  # removed
        ("b", "video", EventType.IMPRESSION, np.nan, 2.0),
        ("b", "pdf", EventType.LIKE, 1.0, 2.0),
    ]
    assert days_used(use_world(uses)).toarray().tolist() == [[1, 2], [1, 0]]


def test_rejected_is_not_use() -> None:
    groups = np.zeros((9, 6), dtype=int)
    groups[:4, :3] = 1
    groups[4:8, 3:] = 1
    groups[8, [0, 3]] = 1  # the last one used one content of each group
    both = scores(fitted("implicit_als", used(groups)), "u8")
    assert both.keys() == {"c1", "c2", "c4", "c5"}
    model = fitted("implicit_als", used(groups, ratings={("u8", "c0"): 1}))
    found = model.recommend("u8", 2)
    assert [s.content_id for s in found] == ["c4", "c5"]
    assert "c0" not in scores(model, "u8")
    # Nothing left to learn from.
    nothing = fitted("implicit_als", used(groups, likes={("u8", "c0"): -1, ("u8", "c3"): -1}))
    assert nothing.recommend("u8", 5) == []
    assert model.predict_rating("u0", "c1") is None
    assert model.explain("u0", "c1") == "Matches the pattern of what you used"


def test_use_repeated_counts_more() -> None:
    """One day with A, three with B: alpha decides how much the second counts more."""
    counts = np.array([[1, 0, 1, 0], [1, 0, 1, 0], [0, 1, 0, 1], [0, 1, 0, 1], [1, 3, 0, 0]])
    found = scores(fitted("implicit_als", used(counts)), "u4")
    assert found["c3"] > found["c2"]


def test_implicit_settings_matter_and_are_saved() -> None:
    data = used(COUNTS)
    model = fitted("implicit_als", data)
    restored = artifact.load(artifact.dump(model))
    for user in data.user_ids:
        assert restored.recommend(user, 9) == model.recommend(user, 9)
    for change in ({"alpha": 1}, {"regularization": 5}, {"epochs": 1}, {"seed": 1}, {"factors": 1}):
        other = fitted("implicit_als", data, **change).factors
        assert not np.array_equal(other.contents, model.factors.contents)
    assert artifact.dump(fitted("implicit_als", data)) == artifact.dump(model)


# All those that learn from ratings


@pytest.mark.parametrize("name", NAMES)
def test_only_what_was_learned_gets_a_score(name: str) -> None:
    data = world(STREAM | {"Late": {"Nobody else": 4.0}})
    ratings = data.ratings.toarray()
    late = data.user_ids.index("Late")
    ratings[late] = 0  # now neither Late nor this content has any rating
    model = fitted(name, replace(data, ratings=csr_array(ratings)))
    for user in ("Late", "unknown"):
        assert model.recommend(user, 10) == []
        assert model.predict_rating(user, "Parasite") is None
    for user, rated in STREAM.items():
        found = scores(model, user)
        assert not found.keys() & ({"Nobody else"} | rated.keys())
    assert model.predict_rating("Yasmine", "Nobody else") is None
    assert model.predict_rating("Yasmine", "zzz") is None


@pytest.mark.parametrize("name", ["bias_only", "sgd_factorization"])
def test_ranked_before_the_limit_of_five(name: str) -> None:
    table: Table = {"a": {"x": 5, "y": 5, "z": 1}, "b": {"x": 5, "z": 1}, "me": {"z": 5, "w": 5}}
    model = fitted(name, table)
    found = model.recommend("me", 10)
    assert found[0].score > 5
    assert model.predict_rating("me", found[0].content_id) == 5


def test_reasons_tell_what_decides() -> None:
    model = fitted("sgd_factorization", STREAM)
    model.factors = replace(
        model.factors,
        content_bias=np.array([0.5, -0.5, 0.5, -0.5, 0, 0, 0, 0]),
        learners=np.tile([1.0], (6, 1)),
        contents=np.array([[0.1], [0.1], [0.9], [-0.1], [0], [0], [0], [0]]),
    )
    ids = model.content_ids
    assert [model.explain("Karim", ids[i]) for i in range(4)] == [
        "Well rated by learners",
        "Matches the pattern of your ratings",
        "Matches the pattern of your ratings",
        "Rated by learners",
    ]


@pytest.mark.parametrize("name", NAMES)
def test_saved_and_read_again(name: str) -> None:
    model = fitted(name, STREAM)
    restored = artifact.load(artifact.dump(model))
    for user in STREAM:
        assert restored.recommend(user, 9) == model.recommend(user, 9)
        assert restored.predict_rating(user, "Parasite") == model.predict_rating(user, "Parasite")


@pytest.mark.parametrize(
    ("name", "wrong"),
    [
        ("bias_only", {"regularization": -1}),
        ("truncated_svd", {"k": 0}),
        ("sgd_factorization", {"rate": 0}),
        ("sgd_factorization", {"validation_share": 1}),
        ("explicit_als", {"regularization": 0}),
        ("implicit_als", {"regularization": 0}),
        ("implicit_als", {"alpha": -1}),
    ],
)
def test_invalid_settings(name: str, wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        registry.get(name).params_model.model_validate(wrong)
