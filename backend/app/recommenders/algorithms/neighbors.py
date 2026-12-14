"""Neighborhoods (chapter 4 of the course): what similar learners, or similar contents, tell.

https://recsys-theta.vercel.app/Chapitre_4_Filtrage_Collaboratif.html

Only ratings are used. Similar means rated alike, by the same people: titles and tags are not read.
The predicted rating is the average of the learner, plus what the k most similar neighbors say. A
content without any neighbor has no score: the course gives it the average of the learner, which is
the same for every such content and cannot rank them.

Contents are ranked by the prediction before it is limited to 1 to 5. Otherwise many would be equal.
"""

from abc import abstractmethod
from bisect import bisect_left
from typing import Literal, NamedTuple

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.sparse import csr_array

from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import Dataset
from app.recommenders.registry import register

Numbers = NDArray[np.float64]
Positions = NDArray[np.int32]

# Below, a variance or a similarity is only a rounding error.
NOTHING = 1e-12
# Similarities equal up to there are equal, so that the order of calculation cannot break a tie.
DECIMALS = 6
# Contents compared at once with all the others.
BLOCK = 256
GOOD_RATING = 4


class KnnParams(Params):
    k: int = Field(3, ge=1, le=200, description="Neighbors used for each content, at most.")
    shrinkage: float = Field(
        2, ge=0, le=100, description="Higher trusts less the neighbors with little in common."
    )
    min_support: int = Field(
        2, ge=1, le=50, description="Ratings in common needed to be compared at all."
    )


class UserKnnParams(KnnParams):
    similarity: Literal["pearson", "cosine"] = Field(
        "pearson",
        description="Pearson compares what each prefers. Cosine compares the ratings themselves.",
    )


class Votes(NamedTuple):
    """What neighbors say about contents, most similar neighbor first."""

    content: Positions
    weight: Numbers
    residual: Numbers  # a rating, minus the average of the learner who gave it


def shrunk_cosine(
    product: Numbers, one: Numbers, other: Numbers, support: Numbers, params: KnnParams
) -> Numbers:
    """The similarity of pairs, from their sums over what they have in common. 0: not neighbors."""
    length = np.sqrt(one * other)
    known = (support >= params.min_support) & (length > NOTHING)
    cosine = np.divide(product, length, out=np.zeros_like(length), where=known)
    weight = np.minimum(cosine, 1) * support / np.maximum(support + params.shrinkage, 1)
    return np.round(np.maximum(weight, 0), DECIMALS)


class Neighborhood(Recommender):
    family = "neighborhood"

    content_ids: list[str]
    user_ids: list[str]
    ratings: csr_array  # one row per learner, one column per content
    k: int

    @abstractmethod
    def _votes(self, learner: int, content: int | None = None) -> Votes:
        """For every content, or for one."""

    def _keep(self, data: Dataset, params: KnnParams) -> None:
        self.content_ids, self.user_ids = data.item_ids, data.user_ids
        self.ratings = csr_array(data.ratings, dtype=np.float32, copy=True)
        self.ratings.eliminate_zeros()
        self.ratings.sort_indices()
        self.k = params.k
        self._center()

    def _center(self) -> None:
        """What follows from the ratings, and is not saved with them."""
        values = self.ratings.data.astype(np.float64)
        counts = np.diff(self.ratings.indptr)
        rows = np.repeat(np.arange(len(counts)), counts)
        sums = np.bincount(rows, values, minlength=len(counts))
        self._means: Numbers = sums / np.maximum(counts, 1)
        self._residuals = csr_array(
            (values - self._means[rows], self.ratings.indices, self.ratings.indptr),
            shape=self.ratings.shape,
        )

    def _learner(self, user_id: str) -> int | None:
        """None without any rating: nothing can be compared."""
        row = bisect_left(self.user_ids, user_id)
        if row == len(self.user_ids) or self.user_ids[row] != user_id:
            return None
        return row if self.ratings.indptr[row] < self.ratings.indptr[row + 1] else None

    def _rated(self, learner: int) -> slice:
        return slice(self.ratings.indptr[learner], self.ratings.indptr[learner + 1])

    def _predict(self, learner: int, votes: Votes) -> Numbers:
        """Not limited to 1 to 5. Not a number without any neighbor."""
        size = len(self.content_ids)
        # Grouped by content, each group still with its most similar neighbor first.
        order = np.argsort(votes.content, kind="stable")
        content = votes.content[order]
        starts = np.searchsorted(content, np.arange(size))
        nearest = np.arange(len(content)) - starts[content] < self.k
        content, order = content[nearest], order[nearest]
        weights = votes.weight[order]
        total = np.bincount(content, weights, minlength=size)
        change = np.bincount(content, weights * votes.residual[order], minlength=size)
        scores = np.full(size, np.nan)
        np.divide(change, total, out=scores, where=total > 0)
        rounded: Numbers = np.round(self._means[learner] + scores, DECIMALS)
        return rounded

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        learner = self._learner(user_id)
        if learner is None or n <= 0:
            return []
        scores = self._predict(learner, self._votes(learner))
        scores[self.ratings.indices[self._rated(learner)]] = np.nan
        return best(self.content_ids, scores, n)

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        learner, content = self._learner(user_id), bisect_left(self.content_ids, content_id)
        if learner is None or content == len(self.content_ids):
            return None
        if self.content_ids[content] != content_id:
            return None
        score = float(self._predict(learner, self._votes(learner, content))[content])
        return None if np.isnan(score) else min(max(score, 1.0), 5.0)

    def get_state(self) -> State:
        return {
            "content_ids": np.array(self.content_ids, dtype=str),
            "user_ids": np.array(self.user_ids, dtype=str),
            "k": np.array(self.k),
            **_arrays("ratings", self.ratings),
        }

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.user_ids = state["user_ids"].tolist()
        self.k = int(state["k"])
        self.ratings = _matrix("ratings", state)
        self._center()


def _arrays(name: str, matrix: csr_array) -> State:
    return {
        f"{name}_data": matrix.data,
        f"{name}_indices": matrix.indices,
        f"{name}_indptr": matrix.indptr,
        f"{name}_shape": np.array(matrix.shape),
    }


def _matrix(name: str, state: State) -> csr_array:
    parts = tuple(state[f"{name}_{part}"] for part in ("data", "indices", "indptr"))
    return csr_array(parts, shape=tuple(state[f"{name}_shape"].tolist()))


@register
class UserKnn(Neighborhood):
    """Compared when a list is asked: with every learner who rated one of the same contents."""

    name = "user_knn"
    label = "Similar learners (User-KNN)"
    description = "What learners who rate like this one rated above their average."
    params_model = UserKnnParams

    params: UserKnnParams

    def fit(self, data: Dataset, params: UserKnnParams) -> None:
        self.params = params
        self._keep(data, params)

    def _center(self) -> None:
        super()._center()
        self._raters = self.ratings.tocsc()

    def _similar(self, learner: int) -> Numbers:
        """One weight per learner, 0 for those who are not neighbors."""
        rated = self._rated(learner)
        starts = self._raters.indptr[self.ratings.indices[rated]]
        counts = self._raters.indptr[self.ratings.indices[rated] + 1] - starts
        # Every rating of these contents, by anyone.
        ends = np.cumsum(counts)
        where = np.arange(ends[-1]) + np.repeat(starts - ends + counts, counts)
        people = self._raters.indices[where]
        theirs = self._raters.data[where].astype(np.float64)
        mine = np.repeat(self.ratings.data[rated].astype(np.float64), counts)

        def total(values: Numbers | None = None) -> Numbers:
            sums = np.bincount(people, values, minlength=len(self.user_ids))
            return sums.astype(np.float64)

        support, product = total(), total(mine * theirs)
        one, other = total(mine * mine), total(theirs * theirs)
        if self.params.similarity == "pearson":
            # Averages over what the two rated, not over all their ratings. Multiplied by the
            # support, these sums are exact: someone who always gives 3 has no variance at all.
            my_sum, their_sum = total(mine), total(theirs)
            product = support * product - my_sum * their_sum
            one = support * one - my_sum * my_sum
            other = support * other - their_sum * their_sum
        weights = shrunk_cosine(product, one, other, support, self.params)
        weights[learner] = 0
        return weights

    def _votes(self, learner: int, content: int | None = None) -> Votes:
        weights = self._similar(learner)
        if content is None:
            people = np.flatnonzero(weights)
        else:
            column = slice(self._raters.indptr[content], self._raters.indptr[content + 1])
            raters = self._raters.indices[column]
            people = raters[weights[raters] > 0]
        # Equal weights: by id, which is the order of the rows.
        people = people[np.argsort(-weights[people], kind="stable")]
        said = self._residuals[people] if content is None else self._residuals[people][:, [content]]
        columns = said.indices if content is None else np.full(said.nnz, content)
        return Votes(
            columns.astype(np.int32),
            np.repeat(weights[people], np.diff(said.indptr)),
            said.data,
        )

    def explain(self, user_id: str, content_id: str) -> str:
        # About several people, never about one: their ratings are private.
        learner = self._learner(user_id)
        if learner is not None:
            content = bisect_left(self.content_ids, content_id)
            if (
                self._predict(learner, self._votes(learner, content))[content]
                > (self._means[learner])
            ):
                return "Well rated by learners with tastes like yours"
        return "Rated by learners with tastes like yours"

    def get_state(self) -> State:
        return super().get_state() | {
            name: np.array(value) for name, value in self.params.model_dump().items()
        }

    def set_state(self, state: State) -> None:
        fields = UserKnnParams.model_fields
        self.params = UserKnnParams.model_validate({name: state[name].item() for name in fields})
        super().set_state(state)


@register
class ItemKnn(Neighborhood):
    """Contents are compared in advance. All the similar ones are kept: the k nearest must be
    chosen among what each learner rated."""

    name = "item_knn"
    label = "Contents rated alike (Item-KNN)"
    description = "Contents that the same people rate like those this learner preferred."
    params_model = KnnParams

    titles: list[str]
    similar: csr_array  # one row and one column per content, symmetrical

    def fit(self, data: Dataset, params: KnnParams) -> None:
        self._keep(data, params)
        self.titles = [item.title for item in data.items]
        self.similar = self._compare(params)

    def _compare(self, params: KnnParams) -> csr_array:
        """Adjusted cosine: ratings are centered on the average of each learner."""
        size = len(self.content_ids)
        centered = self._residuals
        squares, ones = centered.copy(), centered.copy()
        squares.data = centered.data**2
        ones.data = np.ones_like(centered.data)
        by_content = {name: matrix.T.tocsr() for name, matrix in (("c", centered), ("s", squares))}
        by_content["o"] = ones.T.tocsr()
        counts, columns, values = [np.zeros(1, np.int64)], [], []
        for start in range(0, size, BLOCK):
            rows = slice(start, start + BLOCK)
            weights = shrunk_cosine(
                (by_content["c"][rows] @ centered).toarray(),
                (by_content["s"][rows] @ ones).toarray(),
                (by_content["o"][rows] @ squares).toarray(),
                (by_content["o"][rows] @ ones).toarray(),
                params,
            )
            block = np.arange(len(weights))
            weights[block, start + block] = 0
            found, column = np.nonzero(weights)
            counts.append(np.bincount(found, minlength=len(weights)))
            columns.append(column.astype(np.int32))
            values.append(weights[found, column].astype(np.float32))
        if not values:
            return csr_array((size, size), dtype=np.float32)
        parts = np.concatenate(values), np.concatenate(columns), np.cumsum(np.concatenate(counts))
        return csr_array(parts, shape=(size, size))

    def _votes(self, learner: int, content: int | None = None) -> Votes:
        rated = self._rated(learner)
        mine, residuals = self.ratings.indices[rated], self._residuals.data[rated]
        near = self.similar[mine] if content is None else self.similar[mine][:, [content]]
        columns = near.indices if content is None else np.full(near.nnz, content)
        # Equal weights: by id, which is the order of the rows.
        order = np.argsort(-near.data, kind="stable")
        return Votes(
            columns[order].astype(np.int32),
            near.data[order].astype(np.float64),
            np.repeat(residuals, np.diff(near.indptr))[order],
        )

    def explain(self, user_id: str, content_id: str) -> str:
        learner = self._learner(user_id)
        if learner is not None:
            rated = self._rated(learner)
            mine, residuals = self.ratings.indices[rated], self._residuals.data[rated]
            content = bisect_left(self.content_ids, content_id)
            weights = self.similar[[content]].toarray().ravel()[mine]
            # Only the k nearest were used.
            nearest = np.argsort(-weights, kind="stable")[: self.k]
            nearest = nearest[weights[nearest] > 0]
            if len(nearest):
                main = nearest[np.argmax(weights[nearest] * residuals[nearest])]
                title = self.titles[mine[main]]
                if residuals[main] >= 0 and self.ratings.data[rated][main] >= GOOD_RATING:
                    return f"Rated like “{title}”, which you liked"
                return f"Rated like “{title}”, which you rated"
        return "Rated like contents you rated"

    def get_state(self) -> State:
        return {
            **super().get_state(),
            "titles": np.array(self.titles, dtype=str),
            **_arrays("similar", self.similar),
        }

    def set_state(self, state: State) -> None:
        super().set_state(state)
        self.titles = state["titles"].tolist()
        self.similar = _matrix("similar", state)
