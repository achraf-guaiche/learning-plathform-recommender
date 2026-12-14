"""Co-occurrence (chapter 4 of the course, section 11): contents used by the same learners.

https://recsys-theta.vercel.app/Chapitre_4_Filtrage_Collaboratif.html

No rating is needed. Used means opened, played, finished, read, liked or kept; once or ten times is
the same. Not having used a content says nothing: it is not a dislike.

The score of a content is the sum of its similarities with what the learner used, except what they
rejected since. It is not a predicted rating. What they used is not suggested again.
"""

from abc import abstractmethod
from bisect import bisect_left
from typing import Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.sparse import csr_array

from app.recommenders.algorithms.content_based import DAY, rejected
from app.recommenders.algorithms.popularity import INTEREST
from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import EVENT_TYPES, Dataset
from app.recommenders.registry import register

Numbers = NDArray[np.float64]
Positions = NDArray[np.int32]

# Equal up to there is equal, so that the order of calculation cannot break a tie.
DECIMALS = 9
MATRICES = ("used", "history")


class SharedParams(Params):
    min_shared: int = Field(
        2, ge=1, le=100, description="Learners in common needed for two contents to be related."
    )


def signs_of_use(data: Dataset) -> NDArray[np.bool_]:
    """One per event. Removing a like or a favorite is not a sign of interest."""
    events = data.events
    kept = np.isin(events.type, [i for i, type_ in enumerate(EVENT_TYPES) if type_ in INTEREST])
    return np.asarray(kept & ~(events.value == 0))


def used_since(data: Dataset, days: int | None = None) -> csr_array:
    """1 for each content that a learner used, in the last days before the cutoff or ever."""
    events, kept = data.events, signs_of_use(data)
    if days is not None:
        kept &= events.at > data.cutoff.timestamp() * 1_000_000 - days * DAY
    width = max(data.shape[1], 1)
    pairs = np.unique(events.user[kept].astype(np.int64) * width + events.item[kept])
    rows, columns = np.divmod(pairs, width)
    return csr_array((np.ones(len(pairs), dtype=np.int32), (rows, columns)), shape=data.shape)


class SharedLearners(Recommender):
    """Compared when a list is asked: nearly all pairs of contents share someone, and keeping them
    all would take far more memory than what learners used."""

    family = "neighborhood"

    content_ids: list[str]
    titles: list[str]
    user_ids: list[str]
    used: csr_array  # what is compared: one row per learner, one column per content
    history: csr_array  # all that each learner used: 1, or 0 if they rejected it
    min_shared: int

    @abstractmethod
    def _similarity(self, shared: Numbers, one: Numbers, other: Numbers) -> Numbers:
        """From the learners of both contents, of one, and of the other."""

    def _learn(self, data: Dataset, used: csr_array, params: SharedParams) -> None:
        self.content_ids, self.user_ids = data.item_ids, data.user_ids
        self.titles = [item.title for item in data.items]
        self.used, self.min_shared = used, params.min_shared
        self.history = used_since(data)
        rows = np.repeat(np.arange(len(self.user_ids)), np.diff(self.history.indptr))
        bad = rejected(data)
        if len(rows):
            self.history.data -= (
                np.asarray(bad[rows, self.history.indices]).ravel().astype(np.int32)
            )
        self._prepare()

    def _prepare(self) -> None:
        """What follows from the rest, and is not saved with it."""
        self._learners = self.used.T.tocsr()
        self._counts: Numbers = np.diff(self._learners.indptr).astype(np.float64)

    def _past(self, user_id: str) -> tuple[Positions, Positions]:
        """All that the learner used, and what can speak for them."""
        row = bisect_left(self.user_ids, user_id)
        if row == len(self.user_ids) or self.user_ids[row] != user_id:
            return np.empty(0, np.int32), np.empty(0, np.int32)
        own = slice(self.history.indptr[row], self.history.indptr[row + 1])
        everything = self.history.indices[own]
        return everything, everything[self.history.data[own] > 0]

    def _related(self, shared: Numbers, one: Positions, other: Positions) -> Numbers:
        """Similarities of pairs. 0 when too few learners used both."""
        found = np.zeros(len(shared))
        enough = shared >= self.min_shared
        found[enough] = self._similarity(
            shared[enough], self._counts[one[enough]], self._counts[other[enough]]
        )
        return found

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        everything, past = self._past(user_id)
        if n <= 0 or not len(past):
            return []
        shared = self._learners[past] @ self.used
        sources = np.repeat(past, np.diff(shared.indptr))
        related = self._related(shared.data.astype(np.float64), sources, shared.indices)
        total = np.bincount(shared.indices, related, minlength=len(self.content_ids))
        # Whole numbers when nothing is related, and they cannot be "not a number".
        scores: Numbers = np.round(total.astype(np.float64), DECIMALS)
        scores[scores <= 0] = np.nan
        scores[everything] = np.nan
        return best(self.content_ids, scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        _, past = self._past(user_id)
        if len(past):
            content = bisect_left(self.content_ids, content_id)
            learners = self._learners[[content]].indices
            shared = np.bincount(self.used[learners].indices, minlength=len(self.content_ids))
            related = self._related(
                shared[past].astype(np.float64), past, np.full(len(past), content)
            )
            if related.max() > 0:
                return f"Often used with “{self.titles[past[int(related.argmax())]]}”"
        return "Often used with contents you used"

    def get_state(self) -> State:
        state = {
            "content_ids": np.array(self.content_ids, dtype=str),
            "titles": np.array(self.titles, dtype=str),
            "user_ids": np.array(self.user_ids, dtype=str),
            "min_shared": np.array(self.min_shared),
        }
        for name in MATRICES:
            matrix: csr_array = getattr(self, name)
            state[f"{name}_data"] = matrix.data
            state[f"{name}_indices"] = matrix.indices
            state[f"{name}_indptr"] = matrix.indptr
        return state

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.titles = state["titles"].tolist()
        self.user_ids = state["user_ids"].tolist()
        self.min_shared = int(state["min_shared"])
        shape = len(self.user_ids), len(self.content_ids)
        for name in MATRICES:
            parts = tuple(state[f"{name}_{part}"] for part in ("data", "indices", "indptr"))
            setattr(self, name, csr_array(parts, shape=shape))
        self._prepare()


class CoOccurrenceParams(SharedParams):
    days: int = Field(
        365, ge=1, le=10_000, description="Only what learners used in the last days is compared."
    )


@register
class CoOccurrence(SharedLearners):
    name = "co_occurrence"
    label = "Used together (co-occurrence)"
    description = "What the learners of the same contents also used lately. Favors the most used."
    params_model = CoOccurrenceParams

    def fit(self, data: Dataset, params: CoOccurrenceParams) -> None:
        self._learn(data, used_since(data, params.days), params)

    def _similarity(self, shared: Numbers, one: Numbers, other: Numbers) -> Numbers:
        return shared


class ImplicitSimilarityParams(SharedParams):
    similarity: Literal["cosine", "jaccard", "lift"] = Field(
        "cosine",
        description="How much popularity is corrected: cosine a little, Jaccard more, lift fully.",
    )


@register
class ImplicitSimilarity(SharedLearners):
    name = "implicit_similarity"
    label = "Same learners (cosine, Jaccard or lift)"
    description = "Like co-occurrence, but a content used by everyone is not close to everything."
    params_model = ImplicitSimilarityParams

    similarity: str

    def fit(self, data: Dataset, params: ImplicitSimilarityParams) -> None:
        self.similarity = params.similarity
        self._learn(data, used_since(data), params)

    def _similarity(self, shared: Numbers, one: Numbers, other: Numbers) -> Numbers:
        if self.similarity == "jaccard":
            return shared / (one + other - shared)
        if self.similarity == "lift":
            return shared * len(self.user_ids) / (one * other)
        return shared / np.sqrt(one * other)

    def get_state(self) -> State:
        return super().get_state() | {"similarity": np.array(self.similarity)}

    def set_state(self, state: State) -> None:
        self.similarity = str(state["similarity"])
        super().set_state(state)
