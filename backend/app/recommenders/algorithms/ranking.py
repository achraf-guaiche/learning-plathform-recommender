"""Learning to rank (chapter 6 of the course): what is learned is the order, not a rating.

https://recsys-theta.vercel.app/Chapitre_6_Learning_to_Rank.html

Both algorithms give each content a score, the same for everyone, and factors as in chapter 5:
score = bias of the content + product of the factors. Only what they learn from differs:

- pointwise: is this content one that the learner used? Each content alone.
- pairwise: a content used must be above one not used. With the logistic loss, this is BPR.

Not having used a content is not a dislike. Such contents, drawn at random, only serve as contrasts.
A score is not a rating nor a probability, and can be below 0.
"""

from abc import abstractmethod
from bisect import bisect_left
from collections.abc import Iterator
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.sparse import csr_array

from app.recommenders.algorithms.factorization import (
    ENOUGH_TO_VALIDATE,
    START,
    Factorization,
    Factors,
    Numbers,
    Observed,
    Positions,
    check_finite,
    nothing_learned,
    used_and_kept,
    waves,
)
from app.recommenders.base import Params
from app.recommenders.dataset import Dataset
from app.recommenders.registry import register

# The lists compared to choose when to stop: their length, and for how many learners at most.
K = 10
LEARNERS_CHECKED = 1000


class RankingParams(Params):
    factors: int = Field(8, ge=1, le=256, description="Numbers learned for each, beside the bias.")
    regularization: float = Field(
        0.01, ge=0, le=10, description="Higher keeps the numbers smaller, and the lists closer."
    )
    rate: float = Field(
        0.05, gt=0, le=1, description="Size of each correction. Too high, it never settles."
    )
    epochs: int = Field(
        30, ge=1, le=500, description="Times that as many examples as uses are read, at most."
    )
    patience: int = Field(
        6, ge=1, le=100, description="Stop after this many epochs without better lists."
    )
    validation_share: float = Field(
        0.1,
        ge=0,
        le=0.5,
        description="Share of the uses kept aside to see progress. 0: every epoch is done.",
    )
    seed: int = Field(42, ge=0, le=2**31 - 1, description="Same seed, same model.")


# Losses, and how strongly each pushes the score: minus their derivative


def sigmoid(x: Numbers) -> Numbers:
    """Without overflow for any score."""
    return np.asarray(np.exp(-np.logaddexp(0, -x)))


def bce(score: Numbers, used: Numbers) -> Numbers:
    return np.asarray(np.logaddexp(0, score) - used * score)


def bce_push(score: Numbers, used: Numbers) -> Numbers:
    return used - sigmoid(score)


def logistic(difference: Numbers) -> Numbers:
    return np.asarray(np.logaddexp(0, -difference))


def logistic_push(difference: Numbers) -> Numbers:
    return sigmoid(-difference)


def hinge(difference: Numbers, margin: float) -> Numbers:
    return np.maximum(0.0, margin - difference)


def hinge_push(difference: Numbers, margin: float) -> Numbers:
    return (difference < margin).astype(np.float64)


# Contrasts


class Uses:
    """Which contents each learner used, to draw others. Only those that someone used count."""

    def __init__(self, data: Observed, shape: tuple[int, int]) -> None:
        self.contents = np.unique(data.content)  # positions below are positions in it
        self.matrix = csr_array(
            (
                np.ones(len(data.content), dtype=np.int32),
                (data.learner, np.searchsorted(self.contents, data.content)),
            ),
            shape=(shape[0], len(self.contents)),
        )
        self.matrix.sort_indices()
        self.left = len(self.contents) - np.diff(self.matrix.indptr)  # not used, per learner
        # How many contents not used come before each one used. With the learner, always rising.
        rows = np.repeat(np.arange(shape[0]), np.diff(self.matrix.indptr))
        rank = np.arange(self.matrix.nnz) - self.matrix.indptr[rows]
        self._before = rows * (len(self.contents) + 1) + self.matrix.indices - rank

    def others(self, learner: Positions, rng: np.random.Generator) -> Positions:
        """For each learner, a content they did not use: all are as likely. There must be one."""
        drawn = rng.integers(self.left[learner])
        key = learner.astype(np.int64) * (len(self.contents) + 1) + drawn
        skipped = np.searchsorted(self._before, key, side="right") - self.matrix.indptr[learner]
        return np.asarray(self.contents[drawn + skipped], dtype=np.int32)


# Corrections


def correct(
    found: Factors,
    learner: Positions,
    content: Positions,
    push: Numbers,
    rate: float,
    regularization: float,
) -> None:
    """Moves each score up or down by as much as it is pushed. No row has anything in common."""
    p, q = found.learners[learner], found.contents[content]
    bias, push = found.content_bias[content], push[:, None]
    # All from the numbers before this step.
    found.learners[learner] = p + rate * (push * q - regularization * p)
    found.contents[content] = q + rate * (push * p - regularization * q)
    found.content_bias[content] = bias + rate * (push[:, 0] - regularization * bias)


def correct_pairs(
    found: Factors,
    learner: Positions,
    liked: Positions,
    other: Positions,
    push: Numbers,
    rate: float,
    regularization: float,
) -> None:
    """Moves the first content up and the other down. No row has anything in common."""
    p, qi, qj = found.learners[learner], found.contents[liked], found.contents[other]
    bi, bj = found.content_bias[liked], found.content_bias[other]
    found.content_bias[liked] = bi + rate * (push - regularization * bi)
    found.content_bias[other] = bj + rate * (-push - regularization * bj)
    push = push[:, None]
    # All from the numbers before this step.
    found.learners[learner] = p + rate * (push * (qi - qj) - regularization * p)
    found.contents[liked] = qi + rate * (push * p - regularization * qi)
    found.contents[other] = qj + rate * (-push * p - regularization * qj)


def pair_waves(
    learner: Positions, liked: Positions, other: Positions, shape: tuple[int, int]
) -> list[int]:
    """As `factorization.waves`, for two contents at once."""
    learners, contents = [0] * shape[0], [0] * shape[1]
    result = []
    for u, i, j in zip(learner.tolist(), liked.tolist(), other.tolist(), strict=True):
        wave = max(learners[u], contents[i], contents[j])
        learners[u] = contents[i] = contents[j] = wave + 1
        result.append(wave)
    return result


def in_waves(wave: list[int]) -> Iterator[NDArray[np.int64]]:
    """The rows of each wave: those of a wave can be corrected together."""
    found = np.array(wave, dtype=np.int64)
    ends = np.cumsum(np.bincount(found))
    yield from np.split(np.argsort(found, kind="stable"), ends[:-1])


# When to stop


class Check:
    """NDCG on uses kept aside, among all the contents not used in the rest."""

    def __init__(self, uses: Uses, aside: Observed, rng: np.random.Generator) -> None:
        place = np.searchsorted(uses.contents, aside.content)
        place = np.minimum(place, len(uses.contents) - 1)
        known = uses.contents[place] == aside.content
        learner, place = aside.learner[known], place[known]
        self.learners = np.unique(learner)
        if len(self.learners) > LEARNERS_CHECKED:
            drawn = rng.choice(self.learners, LEARNERS_CHECKED, replace=False)
            self.learners = np.sort(drawn)
        mine = np.isin(learner, self.learners)
        self.contents = uses.contents
        self.wanted = np.zeros((len(self.learners), len(self.contents)), dtype=np.bool_)
        self.wanted[np.searchsorted(self.learners, learner[mine]), place[mine]] = True
        self.seen = uses.matrix[self.learners].toarray() > 0

    def ndcg(self, found: Factors) -> float:
        factors = found.contents[self.contents]
        scores = found.content_bias[self.contents] + found.learners[self.learners] @ factors.T
        scores[self.seen] = -np.inf
        top = np.argsort(-scores, axis=1, kind="stable")[:, :K]
        hits = np.take_along_axis(self.wanted, top, axis=1)
        gains = 1 / np.log2(np.arange(hits.shape[1]) + 2)
        possible = np.minimum(self.wanted.sum(axis=1), hits.shape[1])
        return float(np.mean(hits @ gains / np.cumsum(gains)[possible - 1]))


# The algorithms


class Ranking(Factorization):
    family = "ranking"

    @abstractmethod
    def _epoch(
        self, found: Factors, data: Observed, uses: Uses, params: Any, rng: np.random.Generator
    ) -> None:
        """Corrects `found` with one example for each row of `data`, all used by their learner."""

    def _read(self, data: Dataset) -> tuple[csr_array, Observed]:
        return used_and_kept(data)

    def _learn(self, data: Observed, shape: tuple[int, int], params: Any) -> Factors:
        rng = np.random.default_rng(params.seed)
        order = rng.permutation(len(data.learner))
        aside = int(len(order) * params.validation_share)
        if len(order) < ENOUGH_TO_VALIDATE:
            aside = 0
        check, train = data.only(order[:aside]), data.only(order[aside:])
        uses = Uses(train, shape)

        found = nothing_learned(train, shape, params.factors)
        found.mean = np.array(0.0)
        # A content whose only uses were kept aside has no score. A learner in that case has no
        # factors: their list is the same as for everyone.
        self.known = np.zeros(shape[1], dtype=np.bool_)
        self.known[uses.contents] = True
        learners = np.unique(train.learner)
        found.learners[learners] = rng.normal(0, START, (len(learners), params.factors))
        found.contents[uses.contents] = rng.normal(0, START, (len(uses.contents), params.factors))

        # Someone who used everything has nothing to compare.
        train = train.only(uses.left[train.learner] > 0)
        if not len(train.learner):
            # Nothing was learned, and random numbers must not speak.
            self.known[:] = False
            return found
        judge = Check(uses, check, rng) if aside else None
        if judge is not None and not len(judge.learners):
            judge = None
        kept, highest, waited = found, -np.inf, 0
        for _ in range(params.epochs):
            # As in the course: uses drawn one by one, so some come twice and others not at all.
            drawn = rng.integers(len(train.learner), size=len(train.learner))
            with np.errstate(over="ignore", invalid="ignore"):
                self._epoch(found, train.only(drawn), uses, params, rng)
            check_finite(found)
            if judge is None:
                continue
            reached = judge.ndcg(found)
            if reached > highest + 1e-12:
                kept, highest, waited = found.copy(), reached, 0
            else:
                waited += 1
                if waited == params.patience:
                    break
        return found if judge is None else kept

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        return None

    def explain(self, user_id: str, content_id: str) -> str:
        learner, content = self._learner(user_id), bisect_left(self.content_ids, content_id)
        bias = self.factors.content_bias[content]
        if learner is not None:
            match = self.factors.learners[learner] @ self.factors.contents[content]
            if match > max(bias, 0):
                return "Matches the pattern of what you used"
        return "Popular with learners" if bias > 0 else "Used by other learners"


class PointwiseParams(RankingParams):
    contrasts: int = Field(
        1, ge=1, le=20, description="Contents not used that are read for each content used."
    )


@register
class Pointwise(Ranking):
    name = "pointwise_bce"
    label = "Used or not (pointwise)"
    description = "Learns to tell contents that a learner uses from others, one by one."
    params_model = PointwiseParams

    def _epoch(
        self,
        found: Factors,
        data: Observed,
        uses: Uses,
        params: PointwiseParams,
        rng: np.random.Generator,
    ) -> None:
        # Each content used, then its contrasts.
        width = params.contrasts + 1
        learner = np.repeat(data.learner, width)
        content = np.repeat(data.content, width)
        used = np.arange(len(learner)) % width == 0
        content[~used] = uses.others(learner[~used], rng)
        shape = len(found.learners), len(found.contents)
        for rows in in_waves(waves(learner, content, shape)):
            u, i = learner[rows], content[rows]
            push = bce_push(found.predict(u, i), used[rows].astype(np.float64))
            correct(found, u, i, push, params.rate, params.regularization)


class PairwiseParams(RankingParams):
    loss: Literal["logistic", "hinge"] = Field(
        "logistic",
        description="logistic: always a little further apart. hinge: until the margin is reached.",
    )
    margin: float = Field(
        1, gt=0, le=10, description="With hinge only: how far above a content used must be."
    )


@register
class Pairwise(Ranking):
    name = "pairwise"
    label = "Used before not used (pairwise)"
    description = "Learns to place what a learner uses above what they do not."
    params_model = PairwiseParams

    def _epoch(
        self,
        found: Factors,
        data: Observed,
        uses: Uses,
        params: PairwiseParams,
        rng: np.random.Generator,
    ) -> None:
        learner, liked = data.learner, data.content
        other = uses.others(learner, rng)
        shape = len(found.learners), len(found.contents)
        for rows in in_waves(pair_waves(learner, liked, other, shape)):
            u, i, j = learner[rows], liked[rows], other[rows]
            difference = found.predict(u, i) - found.predict(u, j)
            if params.loss == "hinge":
                push = hinge_push(difference, params.margin)
            else:
                push = logistic_push(difference)
            correct_pairs(found, u, i, j, push, params.rate, params.regularization)
