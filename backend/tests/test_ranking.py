from collections import Counter
from typing import Any

import numpy as np
import pytest
from pydantic import ValidationError

from app.models import EventType
from app.recommenders import artifact, registry
from app.recommenders.algorithms import ranking
from app.recommenders.algorithms.factorization import Factors, Observed
from app.recommenders.algorithms.ranking import (
    Uses,
    bce,
    bce_push,
    correct,
    correct_pairs,
    hinge,
    hinge_push,
    in_waves,
    logistic,
    logistic_push,
    pair_waves,
)
from app.recommenders.base import CannotLearn
from app.recommenders.dataset import Dataset
from tests.test_co_occurrence import fitted, world
from tests.test_factorization import observed
from tests.test_neighbors import scores

NAMES = ["pointwise_bce", "pairwise"]


def groups(learners: int = 40, contents: int = 20, **rejections: Any) -> Dataset:
    """Learners of each half use most contents of their half, and a few of the other.

    u03 also used c11, of the other half.
    """
    rng = np.random.default_rng(0)
    uses = [("u03", "c11", EventType.OPEN, np.nan, 2.0)]
    for u in range(learners):
        for i in range(contents):
            same = (u < learners // 2) == (i < contents // 2)
            if rng.random() < (0.6 if same else 0.05):
                uses.append((f"u{u:02}", f"c{i:02}", EventType.OPEN, np.nan, 1.0))
    return world(uses, **rejections)


def factors(p: list[float], q: list[list[float]], b: list[float]) -> Factors:
    return Factors(
        mean=np.array(0.0),
        learner_bias=np.zeros(1),
        content_bias=np.array(b),
        learners=np.array([p]),
        contents=np.array(q),
    )


# Values of the course


def test_the_losses_of_the_course() -> None:
    """Sections 5 and 6, TP 1."""
    differences = np.array([-2.0, 0, 2])
    assert logistic(differences) == pytest.approx([2.126928, 0.693147, 0.126928], abs=1e-6)
    assert logistic_push(np.array([0.0])) == pytest.approx([0.5])  # the derivative is -0.5
    assert hinge(differences, 1) == pytest.approx([3, 1, 0])
    assert hinge_push(differences, 1).tolist() == [1, 1, 0]
    assert bce(np.array([0.0]), np.array([1.0])) == pytest.approx([np.log(2)])
    # The derivative is sigmoid(s) - y: what is pushed is its opposite.
    assert bce_push(np.array([0.0, 0.0]), np.array([1.0, 0.0])) == pytest.approx([0.5, -0.5])
    # Without overflow, however far.
    assert logistic(np.array([-1000.0, 1000])) == pytest.approx([1000, 0])
    assert np.isfinite(bce_push(np.array([-1000.0, 1000]), np.array([1.0, 0]))).all()


def test_one_step_of_the_course() -> None:
    """Section 8 and TP 2."""
    found = factors([0.4, -0.1], [[0.5, 0.3], [-0.2, 0.4]], [0.1, -0.1])
    one, liked, other = (np.array([n], np.int32) for n in (0, 0, 1))
    assert found.predict(one, liked) == pytest.approx([0.27])
    assert found.predict(one, other) == pytest.approx([-0.22])
    push = logistic_push(found.predict(one, liked) - found.predict(one, other))
    assert push == pytest.approx([0.379894], abs=1e-6)
    correct_pairs(found, one, liked, other, push, rate=0.05, regularization=0.01)
    assert found.learners[0, 0] == pytest.approx(0.413096, abs=1e-6)
    # Opposite moves of the two contents, along the learner.
    assert found.contents[0] - np.array([0.5, 0.3]) * (1 - 0.05 * 0.01) == pytest.approx(
        -(found.contents[1] - np.array([-0.2, 0.4]) * (1 - 0.05 * 0.01))
    )
    assert found.predict(one, liked) - found.predict(one, other) > 0.49


# Gradients, against centered finite differences with a step of 1e-6 (TP 2)


def numbers(found: Factors) -> list[np.ndarray[Any, Any]]:
    return [found.learners, found.contents, found.content_bias]


def check_gradients(
    found: Factors, cost: Any, step: Any, rate: float = 1e-4, regularization: float = 0.01
) -> None:
    """What a step changes, divided by its rate, is minus the gradient of the local cost."""
    moved = Factors(**{name: value.copy() for name, value in vars(found).items()})
    step(moved, rate, regularization)
    for before, after in zip(numbers(found), numbers(moved), strict=True):
        for index in np.ndindex(before.shape):
            saved = before[index]
            before[index] = saved + 1e-6
            higher = cost(found, regularization)
            before[index] = saved - 1e-6
            lower = cost(found, regularization)
            before[index] = saved
            gradient = (higher - lower) / 2e-6
            assert (saved - after[index]) / rate == pytest.approx(gradient, abs=1e-6)


def penalty(found: Factors, contents: list[int], regularization: float) -> float:
    total = (found.learners[0] ** 2).sum()
    total += sum((found.contents[i] ** 2).sum() + found.content_bias[i] ** 2 for i in contents)
    return float(regularization / 2 * total)


def course_example() -> Factors:
    return factors([0.4, -0.1], [[0.5, 0.3], [-0.2, 0.4], [0.3, 0.3]], [0.1, -0.1, 0.0])


ONE, LIKED, OTHER = (np.array([n], np.int32) for n in (0, 0, 1))


@pytest.mark.parametrize("loss", ["logistic", "hinge"])
@pytest.mark.parametrize("liked_bias", [0.1, -1.0])  # the hinge is 0 above its margin
def test_pairwise_gradients(loss: str, liked_bias: float) -> None:
    start = course_example()
    start.content_bias[0] = liked_bias

    def difference(found: Factors) -> Any:
        return found.predict(ONE, LIKED) - found.predict(ONE, OTHER)

    def cost(found: Factors, regularization: float) -> float:
        lost = logistic(difference(found)) if loss == "logistic" else hinge(difference(found), 1)
        return float(lost[0]) + penalty(found, [0, 1], regularization)

    def step(found: Factors, rate: float, regularization: float) -> None:
        d = difference(found)
        push = logistic_push(d) if loss == "logistic" else hinge_push(d, 1)
        correct_pairs(found, ONE, LIKED, OTHER, push, rate, regularization)

    check_gradients(start, cost, step)


@pytest.mark.parametrize("used", [1.0, 0.0])
def test_pointwise_gradients(used: float) -> None:
    def cost(found: Factors, regularization: float) -> float:
        lost = bce(found.predict(ONE, OTHER), np.array([used]))
        return float(lost[0]) + penalty(found, [1], regularization)

    def step(found: Factors, rate: float, regularization: float) -> None:
        push = bce_push(found.predict(ONE, OTHER), np.array([used]))
        correct(found, ONE, OTHER, push, rate, regularization)

    check_gradients(course_example(), cost, step)


# Contrasts


def test_contrasts_are_contents_not_used_all_equally_likely() -> None:
    data = observed([(0, 2, 1), (0, 5, 1), (0, 6, 1), (1, 3, 1), (2, 2, 1), (2, 3, 1), (2, 5, 1)])
    uses = Uses(data, (3, 9))
    # Contents 0, 1, 4, 7 and 8 were used by nobody: they are never drawn.
    assert uses.contents.tolist() == [2, 3, 5, 6]
    assert uses.left.tolist() == [1, 3, 1]
    rng = np.random.default_rng(0)
    for learner, expected in ((0, {3}), (1, {2, 5, 6}), (2, {6})):
        drawn = Counter(uses.others(np.full(3000, learner, np.int32), rng).tolist())
        assert set(drawn) == expected
        assert all(abs(count - 3000 / len(expected)) < 150 for count in drawn.values())


def test_waves_of_pairs_give_the_same_result_as_one_by_one() -> None:
    rng = np.random.default_rng(1)
    u, i, j = (rng.integers(n, size=300).astype(np.int32) for n in (20, 15, 15))
    start = Factors(
        mean=np.array(0.0),
        learner_bias=np.zeros(20),
        content_bias=rng.normal(size=15),
        learners=rng.normal(size=(20, 3)),
        contents=rng.normal(size=(15, 3)),
    )

    def run(groups: Any) -> Factors:
        found = Factors(**{name: value.copy() for name, value in vars(start).items()})
        for rows in groups:
            d = found.predict(u[rows], i[rows]) - found.predict(u[rows], j[rows])
            correct_pairs(found, u[rows], i[rows], j[rows], logistic_push(d), 0.1, 0.01)
        return found

    one_by_one = run([np.array([row]) for row in range(300)])
    grouped = list(in_waves(pair_waves(u, i, j, (20, 15))))
    assert len(grouped) < 150
    together = run(grouped)
    for a, b in zip(numbers(one_by_one), numbers(together), strict=True):
        np.testing.assert_allclose(a, b, rtol=1e-12)


# What they learn


@pytest.mark.parametrize("name", NAMES)
def test_each_group_gets_its_own_contents(name: str) -> None:
    """In the top 3 of 40 learners: 60 of 120 from the other group by chance, about 90 for the
    first epochs, which only learn which contents are used most. All epochs are done: with this
    little data, the uses kept aside choose an early one."""
    data = groups()
    model = fitted(name, data, validation_share=0, epochs=30)
    wrong = sum(
        (found.content_id < "c10") != (user < "u20")
        for user in data.user_ids
        for found in model.recommend(user, 3)
    )
    assert wrong <= 20


@pytest.mark.parametrize("name", NAMES)
def test_what_was_used_or_rejected_is_not_suggested(name: str) -> None:
    data = groups(ratings={("u03", "c11"): 1})
    model = fitted(name, data)
    events = zip(data.events.user.tolist(), data.events.item.tolist(), strict=True)
    mine = {data.item_ids[item] for user, item in events if user == 3}
    assert "c11" in mine
    assert not mine & set(scores(model, "u03"))
    assert model.predict_rating("u03", "c00") is None
    assert model.recommend("nobody", 5) == []


def test_a_rejected_content_teaches_nothing_good(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[Observed] = []
    real = ranking.Pairwise._epoch

    def watched(self: Any, found: Factors, data: Observed, *rest: Any) -> None:
        seen.append(data)
        real(self, found, data, *rest)

    monkeypatch.setattr(ranking.Pairwise, "_epoch", watched)
    data = groups(ratings={("u03", "c11"): 1})
    fitted("pairwise", data, validation_share=0, epochs=3)
    rejected = (data.user_ids.index("u03"), data.item_ids.index("c11"))
    assert all(
        rejected not in set(zip(d.learner.tolist(), d.content.tolist(), strict=True)) for d in seen
    )


@pytest.mark.parametrize("name", NAMES)
def test_the_seed_decides_and_the_model_is_saved(name: str) -> None:
    data = groups()
    model = fitted(name, data)
    assert artifact.dump(fitted(name, data)) == artifact.dump(model)
    other = fitted(name, data, seed=1)
    assert not np.array_equal(other.factors.contents, model.factors.contents)
    restored = artifact.load(artifact.dump(model))
    for user in data.user_ids:
        assert restored.recommend(user, 9) == model.recommend(user, 9)
        assert restored.explain(user, "c00") == model.explain(user, "c00")


def test_the_best_epoch_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    reached = iter([0.2, 0.5, 0.4, 0.3, 0.1, 0.6])
    kept: list[np.ndarray[Any, Any]] = []
    real = ranking.Check.ndcg

    def watched(self: Any, found: Factors) -> float:
        real(self, found)
        kept.append(found.contents.copy())
        return next(reached)

    monkeypatch.setattr(ranking.Check, "ndcg", watched)
    model = fitted("pairwise", groups(), patience=3, epochs=10)
    assert len(kept) == 5  # stopped three epochs after the best
    np.testing.assert_array_equal(model.factors.contents, kept[1])


def test_the_check_is_ndcg() -> None:
    uses = Uses(observed([(0, 0, 1), (1, 1, 1), (0, 2, 1), (1, 3, 1)]), (2, 4))
    aside = observed([(0, 1, 1), (0, 3, 1), (1, 2, 1), (1, 9, 1)])
    check = ranking.Check(uses, aside, np.random.default_rng(0))
    # Learner 0 can get 1 or 3, learner 1 can get 0 or 2. Content 9 is unknown.
    found = factors([0.0], [[0.0]] * 4, [4.0, 3.0, 2.0, 1.0])
    found.learners = np.zeros((2, 1))
    # Learner 0: 1 then 3, both wanted. Learner 1: 0 then 2, the second wanted.
    second = 1 / np.log2(3)
    assert check.ndcg(found) == pytest.approx((1 + (second / 1)) / 2)


@pytest.mark.parametrize("name", NAMES)
def test_contents_and_learners_without_uses(name: str) -> None:
    uses = [("a", "x", EventType.OPEN, np.nan, 1.0), ("a", "y", EventType.OPEN, np.nan, 1.0)]
    uses += [("b", "x", EventType.OPEN, np.nan, 1.0), ("c", "z", EventType.LIKE, 0.0, 1.0)]
    model = fitted(name, world(uses))
    assert [s.content_id for s in model.recommend("b", 5)] == ["y"]
    # a used all that anyone used; c only removed a like: nothing to learn from.
    assert model.recommend("a", 5) == model.recommend("c", 5) == []
    assert model.explain("b", "y") in {
        "Matches the pattern of what you used",
        "Popular with learners",
        "Used by other learners",
    }


def test_reasons_tell_what_decides() -> None:
    model = fitted("pairwise", groups())
    model.factors.content_bias[:3] = [0.5, -0.5, -0.5]
    model.factors.contents[:3] = [[0.05] * 8, [0.0] * 8, [1.0] * 8]
    model.factors.learners[0] = [1.0] * 8
    assert [model.explain("u00", f"c0{i}") for i in range(3)] == [
        "Popular with learners",
        "Used by other learners",
        "Matches the pattern of what you used",
    ]


def test_too_high_a_rate_is_explained() -> None:
    with pytest.raises(CannotLearn, match="lower rate"):
        fitted("pointwise_bce", groups(), rate=1, regularization=10, validation_share=0)


@pytest.mark.parametrize(
    ("name", "wrong"),
    [
        ("pairwise", {"loss": "square"}),
        ("pairwise", {"margin": 0}),
        ("pointwise_bce", {"contrasts": 0}),
        ("pointwise_bce", {"rate": 0}),
    ],
)
def test_invalid_settings(name: str, wrong: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        registry.get(name).params_model.model_validate(wrong)


def test_settings_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
    data = groups()
    one = fitted("pairwise", data, loss="hinge", validation_share=0, epochs=3)
    other = fitted("pairwise", data, loss="hinge", margin=3, validation_share=0, epochs=3)
    assert not np.array_equal(one.factors.contents, other.factors.contents)

    examples: list[int] = []
    real = ranking.correct

    def counted(found: Factors, learner: Any, *rest: Any) -> None:
        examples.append(len(learner))
        real(found, learner, *rest)

    monkeypatch.setattr(ranking, "correct", counted)
    fitted("pointwise_bce", data, contrasts=3, validation_share=0, epochs=1)
    events = zip(data.events.user.tolist(), data.events.item.tolist(), strict=True)
    assert sum(examples) == len(set(events)) * 4


def test_uses_are_drawn_as_in_the_course(monkeypatch: pytest.MonkeyPatch) -> None:
    """With replacement: some twice, others not at all, as many as there are."""
    seen: list[Observed] = []
    real = ranking.Pairwise._epoch

    def watched(self: Any, found: Factors, data: Observed, *rest: Any) -> None:
        seen.append(data)
        real(self, found, data, *rest)

    monkeypatch.setattr(ranking.Pairwise, "_epoch", watched)
    data = groups()
    fitted("pairwise", data, validation_share=0, epochs=2)
    first, second = (
        Counter(zip(d.learner.tolist(), d.content.tolist(), strict=True)) for d in seen
    )
    total = len(set(zip(data.events.user.tolist(), data.events.item.tolist(), strict=True)))
    assert sum(first.values()) == total
    assert max(first.values()) >= 2
    assert len(first) < total
    assert first != second


def test_random_numbers_do_not_speak(monkeypatch: pytest.MonkeyPatch) -> None:
    learned: list[Observed] = []
    real = ranking.Uses.__init__

    def watched(self: Any, data: Observed, shape: Any) -> None:
        learned.append(data)
        real(self, data, shape)

    monkeypatch.setattr(ranking.Uses, "__init__", watched)
    model = fitted("pairwise", groups(), validation_share=0.5, epochs=1)
    (train,) = learned
    unseen = np.ones(len(model.user_ids), dtype=np.bool_)
    unseen[train.learner] = False
    assert unseen.any()
    assert not model.factors.learners[unseen].any()
    assert model.factors.learners[~unseen].all()
