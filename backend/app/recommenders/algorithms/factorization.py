"""Matrix factorization (chapter 5 of the course): a few numbers for each learner and each content.

https://recsys-theta.vercel.app/Chapitre_5_Factorisation_Matricielle.html

Only ratings are used, except by implicit ALS. The predicted rating is the average of all, plus how
generous the learner is, plus how well rated the content is, plus how well the two match: the
product of their factors. The factors are learned, and have no name: nothing says that one of them
means "science".

A learner without any rating, or a content that nobody rated, has no factors: there is no score. As
in `neighbors`, contents are ranked before the limit of 1 to 5, or many would be equal.
"""

from abc import abstractmethod
from bisect import bisect_left
from dataclasses import dataclass, fields, replace
from typing import Any

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.sparse import csr_array
from scipy.sparse.linalg import svds

from app.recommenders.algorithms.co_occurrence import signs_of_use
from app.recommenders.algorithms.content_based import DAY, rejected
from app.recommenders.base import CannotLearn, Params, Recommender, Scored, State, best
from app.recommenders.dataset import Dataset
from app.recommenders.registry import register

Numbers = NDArray[np.float64]
Positions = NDArray[np.int32]

# Equal up to there is equal, so that the order of calculation cannot break a tie.
DECIMALS = 9
# Below this many ratings, none is kept aside to choose when to stop.
ENOUGH_TO_VALIDATE = 50
# Factors start small but not at 0, where they would stay forever.
START = 0.1


@dataclass
class Observed:
    """One row per rating, or per content used by a learner."""

    learner: Positions
    content: Positions
    rating: Numbers

    def only(self, rows: NDArray[Any]) -> "Observed":
        return Observed(self.learner[rows], self.content[rows], self.rating[rows])


@dataclass
class Factors:
    """What is learned."""

    mean: Numbers  # one number
    learner_bias: Numbers
    content_bias: Numbers
    learners: Numbers  # one row per learner
    contents: Numbers  # one row per content

    def copy(self) -> "Factors":
        return replace(self, **{f.name: getattr(self, f.name).copy() for f in fields(self)})

    def predict(self, learner: Positions, content: Positions) -> Numbers:
        match = np.einsum("ij,ij->i", self.learners[learner], self.contents[content])
        total: Numbers = self.mean + self.learner_bias[learner] + self.content_bias[content] + match
        return total


def nothing_learned(data: Observed, shape: tuple[int, int], factors: int) -> Factors:
    return Factors(
        mean=np.array(data.rating.mean() if len(data.rating) else 0.0),
        learner_bias=np.zeros(shape[0]),
        content_bias=np.zeros(shape[1]),
        learners=np.zeros((shape[0], factors)),
        contents=np.zeros((shape[1], factors)),
    )


def _rows(matrix: csr_array) -> Observed:
    learners = np.repeat(np.arange(matrix.shape[0], dtype=np.int32), np.diff(matrix.indptr))
    return Observed(learners, matrix.indices.astype(np.int32), matrix.data.astype(np.float64))


class Factorization(Recommender):
    family = "factorization"

    content_ids: list[str]
    user_ids: list[str]
    rated: csr_array  # or used: not suggested again
    known: NDArray[np.bool_]  # contents with something learned
    factors: Factors

    @abstractmethod
    def _learn(self, data: Observed, shape: tuple[int, int], params: Any) -> Factors: ...

    def _read(self, data: Dataset) -> tuple[csr_array, Observed]:
        """What not to suggest again, and what to learn from."""
        rated = csr_array(data.ratings, dtype=np.float32, copy=True)
        rated.eliminate_zeros()
        rated.sort_indices()
        return rated, _rows(rated)

    def fit(self, data: Dataset, params: Any) -> None:
        self.content_ids, self.user_ids = data.item_ids, data.user_ids
        self.rated, observed = self._read(data)
        self.known = np.bincount(observed.content, minlength=data.shape[1]) > 0
        self.factors = self._learn(observed, data.shape, params)

    def _learner(self, user_id: str) -> int | None:
        row = bisect_left(self.user_ids, user_id)
        if row == len(self.user_ids) or self.user_ids[row] != user_id:
            return None
        return row if self.rated.indptr[row] < self.rated.indptr[row + 1] else None

    def _scores(self, learner: int) -> Numbers:
        found = self.factors
        scores = found.mean + found.learner_bias[learner] + found.content_bias
        rounded: Numbers = np.round(scores + found.contents @ found.learners[learner], DECIMALS)
        rounded[~self.known] = np.nan
        return rounded

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        learner = self._learner(user_id)
        if learner is None or n <= 0:
            return []
        scores = self._scores(learner)
        own = slice(self.rated.indptr[learner], self.rated.indptr[learner + 1])
        scores[self.rated.indices[own]] = np.nan
        return best(self.content_ids, scores, n)

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        learner, content = self._learner(user_id), bisect_left(self.content_ids, content_id)
        if learner is None or content == len(self.content_ids):
            return None
        if self.content_ids[content] != content_id or not self.known[content]:
            return None
        return float(min(max(self._scores(learner)[content], 1.0), 5.0))

    def explain(self, user_id: str, content_id: str) -> str:
        learner, content = self._learner(user_id), bisect_left(self.content_ids, content_id)
        bias = self.factors.content_bias[content]
        if learner is not None:
            match = self.factors.learners[learner] @ self.factors.contents[content]
            if match > max(bias, 0):
                return "Matches the pattern of your ratings"
        return "Well rated by learners" if bias > 0 else "Rated by learners"

    def get_state(self) -> State:
        return {
            "content_ids": np.array(self.content_ids, dtype=str),
            "user_ids": np.array(self.user_ids, dtype=str),
            "known": self.known,
            "rated_data": self.rated.data,
            "rated_indices": self.rated.indices,
            "rated_indptr": self.rated.indptr,
            **{f.name: getattr(self.factors, f.name) for f in fields(Factors)},
        }

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.user_ids = state["user_ids"].tolist()
        self.known = state["known"]
        parts = state["rated_data"], state["rated_indices"], state["rated_indptr"]
        self.rated = csr_array(parts, shape=(len(self.user_ids), len(self.content_ids)))
        self.factors = Factors(**{f.name: state[f.name] for f in fields(Factors)})


class RankingOnly(Factorization):
    """Scores that are not ratings: near 0, nothing links the learner and the content."""

    reason: str

    def _scores(self, learner: int) -> Numbers:
        scores = super()._scores(learner)
        scores[scores <= 0] = np.nan
        return scores

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        return None

    def explain(self, user_id: str, content_id: str) -> str:
        return self.reason


# Biases only


class BiasParams(Params):
    regularization: float = Field(
        0.05, ge=0, le=10, description="Higher keeps every prediction closer to the average."
    )


def learn_biases(data: Observed, shape: tuple[int, int], regularization: float) -> Factors:
    """The best biases for learners, then for contents, until they stop moving.

    Each rating carries its own penalty, as in the course, so a bias is an average divided by
    1 + regularization, however many ratings there are.
    """
    found = nothing_learned(data, shape, 0)
    centered = data.rating - found.mean
    counts = [
        np.maximum(np.bincount(rows, minlength=size), 1) * (1 + regularization)
        for rows, size in zip((data.learner, data.content), shape, strict=True)
    ]
    for _ in range(1000):
        before = found.content_bias
        left = centered - found.content_bias[data.content]
        found.learner_bias = np.bincount(data.learner, left, minlength=shape[0]) / counts[0]
        left = centered - found.learner_bias[data.learner]
        found.content_bias = np.bincount(data.content, left, minlength=shape[1]) / counts[1]
        if np.abs(found.content_bias - before).max(initial=0) < 1e-10:
            break
    return found


@register
class BiasOnly(Factorization):
    """The same list for everyone, apart from what each one rated. The factors must beat it."""

    name = "bias_only"
    label = "Biases only"
    description = "How well rated each content is, once the generosity of each learner is removed."
    params_model = BiasParams

    def _learn(self, data: Observed, shape: tuple[int, int], params: BiasParams) -> Factors:
        return learn_biases(data, shape, params.regularization)


# Truncated SVD


class TruncatedSvdParams(Params):
    k: int = Field(3, ge=1, le=256, description="Factors kept, the most important ones.")


@register
class TruncatedSvd(RankingOnly):
    """Needs a full matrix, so a missing rating is read as 0. That is wrong for a rating, but says
    who rated what: the result ranks contents and predicts no rating."""

    name = "truncated_svd"
    label = "Truncated SVD"
    description = "Summary of who rated what. For teaching: it reads a missing rating as 0."
    params_model = TruncatedSvdParams
    reason = "Matches the pattern of your ratings"

    def _learn(self, data: Observed, shape: tuple[int, int], params: TruncatedSvdParams) -> Factors:
        found = nothing_learned(data, shape, params.k)
        found.mean = np.array(0.0)
        smallest = min(shape)
        if not len(data.rating):
            return found
        matrix = csr_array((data.rating, (data.learner, data.content)), shape=shape)
        if params.k < smallest - 1:
            # Always from the same start, so that the same ratings give the same file.
            start = np.random.default_rng(0).normal(size=smallest)
            left, values, right = svds(matrix, k=params.k, v0=start)
        else:
            left, values, right = np.linalg.svd(matrix.toarray(), full_matrices=False)
        order = np.argsort(-values)[: params.k]
        root = np.sqrt(values[order])
        found.learners = left[:, order] * root
        found.contents = right[order].T * root
        return found


# Learned step by step


class SteppedParams(BiasParams):
    factors: int = Field(3, ge=1, le=256, description="Numbers learned for each, beside its bias.")
    epochs: int = Field(40, ge=1, le=500, description="Times that every rating is read, at most.")
    patience: int = Field(
        8, ge=1, le=100, description="Stop after this many epochs without progress."
    )
    validation_share: float = Field(
        0.1,
        ge=0,
        le=0.5,
        description="Share of the ratings kept aside to see progress. 0: every epoch is done.",
    )
    seed: int = Field(42, ge=0, le=2**31 - 1, description="Same seed, same model.")


def rmse(found: Factors, data: Observed) -> float:
    errors = data.rating - found.predict(data.learner, data.content)
    return float(np.sqrt(np.mean(errors**2)))


class Stepped(Factorization):
    """Reads all the ratings several times, and keeps the epoch that predicted best."""

    @abstractmethod
    def _epoch(
        self, found: Factors, data: Observed, params: Any, rng: np.random.Generator
    ) -> None: ...

    def _learn(self, data: Observed, shape: tuple[int, int], params: Any) -> Factors:
        rng = np.random.default_rng(params.seed)
        # Ratings have no date in a dataset: the ones kept aside are drawn at random. They are part
        # of the training data: the evaluation never sees a later rating used here.
        order = rng.permutation(len(data.rating))
        aside = int(len(order) * params.validation_share)
        if len(order) < ENOUGH_TO_VALIDATE:
            aside = 0
        check, train = data.only(order[:aside]), data.only(order[aside:])

        found = nothing_learned(train, shape, params.factors)
        found.learners = rng.normal(0, START, found.learners.shape)
        found.contents = rng.normal(0, START, found.contents.shape)
        # Random numbers must not speak for those whose only ratings were kept aside.
        found.learners[np.bincount(train.learner, minlength=shape[0]) == 0] = 0
        found.contents[np.bincount(train.content, minlength=shape[1]) == 0] = 0
        kept, lowest, waited = found.copy(), rmse(found, check) if aside else np.inf, 0
        for _ in range(params.epochs):
            self._epoch(found, train, params, rng)
            if not aside:
                continue
            error = rmse(found, check)
            if error < lowest - 1e-8:
                kept, lowest, waited = found.copy(), error, 0
            else:
                waited += 1
                if waited == params.patience:
                    break
        return kept if aside else found


# Stochastic gradient descent


class SgdParams(SteppedParams):
    rate: float = Field(
        0.02, gt=0, le=1, description="Size of each correction. Too high, it never settles."
    )


def waves(learner: Positions, content: Positions, shape: tuple[int, int]) -> list[int]:
    """When each rating can be read: after the previous ones of its learner and of its content.

    Ratings of the same wave have nothing in common, so reading them together gives exactly what
    reading them one by one would, hundreds of times faster.
    """
    learners, contents = [0] * shape[0], [0] * shape[1]
    result = []
    for u, i in zip(learner.tolist(), content.tolist(), strict=True):
        a, b = learners[u], contents[i]
        wave = a if a > b else b
        learners[u] = contents[i] = wave + 1
        result.append(wave)
    return result


def check_finite(found: Factors) -> None:
    if not all(np.isfinite(getattr(found, f.name)).all() for f in fields(found)):
        raise CannotLearn("The numbers grew without limit. Choose a lower rate.")


def descend(found: Factors, data: Observed, rate: float, regularization: float) -> None:
    """One epoch: each rating corrects its learner and its content, in this order."""
    shape = len(found.learner_bias), len(found.content_bias)
    wave = np.array(waves(data.learner, data.content, shape), dtype=np.int64)
    order = np.argsort(wave, kind="stable")
    data = data.only(order)
    ends = np.cumsum(np.bincount(wave)).tolist()
    start = 0
    # Checked once, at the end.
    with np.errstate(over="ignore", invalid="ignore"):
        for end in ends:
            u, i = data.learner[start:end], data.content[start:end]
            p, q = found.learners[u], found.contents[i]
            bu, bi = found.learner_bias[u], found.content_bias[i]
            error = data.rating[start:end] - (found.mean + bu + bi + np.einsum("ij,ij->i", p, q))
            found.learner_bias[u] = bu + rate * (error - regularization * bu)
            found.content_bias[i] = bi + rate * (error - regularization * bi)
            error = error[:, None]
            # Both from the factors before this step.
            found.learners[u] = p + rate * (error * q - regularization * p)
            found.contents[i] = q + rate * (error * p - regularization * q)
            start = end
    check_finite(found)


@register
class SgdFactorization(Stepped):
    name = "sgd_factorization"
    label = "Factorization (SGD)"
    description = "Learns from each rating what makes a learner and a content match."
    params_model = SgdParams

    def _epoch(
        self, found: Factors, data: Observed, params: SgdParams, rng: np.random.Generator
    ) -> None:
        shuffled = data.only(rng.permutation(len(data.rating)))
        descend(found, shuffled, params.rate, params.regularization)


# Alternating least squares


class ExplicitAlsParams(SteppedParams):
    # Without any, a learner with fewer ratings than factors has many equally good solutions.
    regularization: float = Field(
        0.05, ge=0.0001, le=10, description="Higher keeps every prediction closer to the average."
    )
    epochs: int = Field(20, ge=1, le=200, description="Times that everything is solved, at most.")


def solve(
    mine: Positions, other: Positions, target: Numbers, theirs: Numbers, size: int, penalty: float
) -> Numbers:
    """For each row of one side, the best numbers when the other side does not move.

    `theirs` are the numbers of the other side, one row for each. The penalty counts once for each
    rating, as in the objective of the gradient descent. A row without any rating gets zeros.
    """
    order = np.argsort(mine, kind="stable")
    other, target = other[order], target[order]
    ends = np.cumsum(np.bincount(mine, minlength=size))
    width = theirs.shape[1]
    found, identity = np.zeros((size, width)), np.eye(width)
    start = 0
    for row, end in enumerate(ends.tolist()):
        if end > start:
            x = theirs[other[start:end]]
            found[row] = np.linalg.solve(
                x.T @ x + penalty * (end - start) * identity, x.T @ target[start:end]
            )
        start = end
    return found


@register
class ExplicitAls(Stepped):
    """The objective of the gradient descent, without any rate to choose."""

    name = "explicit_als"
    label = "Factorization (explicit ALS)"
    description = "Like SGD, but finds the best learners, then the best contents, in turn."
    params_model = ExplicitAlsParams

    def _epoch(
        self, found: Factors, data: Observed, params: ExplicitAlsParams, rng: np.random.Generator
    ) -> None:
        centered = data.rating - found.mean
        # The bias is solved with the factors, as the weight of a column of ones.
        left = centered - found.content_bias[data.content]
        theirs = np.column_stack([np.ones(len(found.contents)), found.contents])
        solved = solve(
            data.learner, data.content, left, theirs, len(found.learners), params.regularization
        )
        found.learner_bias, found.learners = solved[:, 0], solved[:, 1:]
        left = centered - found.learner_bias[data.learner]
        theirs = np.column_stack([np.ones(len(found.learners)), found.learners])
        solved = solve(
            data.content, data.learner, left, theirs, len(found.contents), params.regularization
        )
        found.content_bias, found.contents = solved[:, 0], solved[:, 1:]


class ImplicitAlsParams(Params):
    factors: int = Field(2, ge=1, le=256, description="Numbers learned for each.")
    alpha: float = Field(
        10, ge=0, le=1000, description="How much more a content used counts than one never used."
    )
    regularization: float = Field(
        0.1, ge=0.0001, le=1000, description="Higher keeps the factors smaller."
    )
    epochs: int = Field(20, ge=1, le=200, description="Times that everything is solved.")
    seed: int = Field(42, ge=0, le=2**31 - 1, description="Same seed, same model.")


def days_used(data: Dataset) -> csr_array:
    """On how many days each learner used each content.

    Not the number of events: reading a PDF makes one for each page, and a video paused ten times
    was not watched ten times.
    """
    events, kept = data.events, signs_of_use(data)
    width = max(data.shape[1], 1)
    pairs = events.user[kept].astype(np.int64) * width + events.item[kept]
    days = np.unique(np.column_stack([pairs, events.at[kept] // DAY]), axis=0)
    unique, counts = np.unique(days[:, 0], return_counts=True)
    rows, columns = np.divmod(unique, width)
    return csr_array((counts.astype(np.float64), (rows, columns)), shape=data.shape)


def used_and_kept(data: Dataset) -> tuple[csr_array, Observed]:
    """All that each learner used, and the same without what they rejected.

    Used then rejected: like never used, but still not suggested again.
    """
    used = days_used(data)
    observed = _rows(used)
    if len(observed.rating):
        bad = np.asarray(rejected(data)[observed.learner, observed.content]).ravel()
        observed = observed.only(bad == 0)
    return csr_array(used, dtype=np.float32), observed


def solve_implicit(
    mine: Positions,
    other: Positions,
    confidence: Numbers,
    theirs: Numbers,
    size: int,
    penalty: float,
) -> Numbers:
    """Like `solve`, but what was never used counts too, as 0 with a confidence of 1.

    That part is the same for every row, so it is calculated once (section 15 of the course).
    """
    order = np.argsort(mine, kind="stable")
    other, confidence = other[order], confidence[order]
    ends = np.cumsum(np.bincount(mine, minlength=size))
    shared = theirs.T @ theirs + penalty * np.eye(theirs.shape[1])
    found = np.zeros((size, theirs.shape[1]))
    start = 0
    for row, end in enumerate(ends.tolist()):
        if end > start:
            x, c = theirs[other[start:end]], confidence[start:end]
            found[row] = np.linalg.solve(shared + (x.T * (c - 1)) @ x, x.T @ c)
        start = end
    return found


@register
class ImplicitAls(RankingOnly):
    """Learns from what was used, not from ratings."""

    name = "implicit_als"
    label = "Factorization (implicit ALS)"
    description = "Learns from what learners use, and how often, what makes them match a content."
    params_model = ImplicitAlsParams
    reason = "Matches the pattern of what you used"

    def _read(self, data: Dataset) -> tuple[csr_array, Observed]:
        return used_and_kept(data)

    def _learn(self, data: Observed, shape: tuple[int, int], params: ImplicitAlsParams) -> Factors:
        rng = np.random.default_rng(params.seed)
        found = nothing_learned(data, shape, params.factors)
        found.mean = np.array(0.0)
        # The learners are solved first, so only the contents need a start.
        found.contents = rng.normal(0, START, found.contents.shape)
        confidence = 1 + params.alpha * data.rating
        for _ in range(params.epochs):
            found.learners = solve_implicit(
                data.learner,
                data.content,
                confidence,
                found.contents,
                shape[0],
                params.regularization,
            )
            found.contents = solve_implicit(
                data.content,
                data.learner,
                confidence,
                found.learners,
                shape[1],
                params.regularization,
            )
        return found
