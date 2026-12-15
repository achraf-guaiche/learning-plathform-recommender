"""Content-based (chapter 3 of the course): what resembles the contents that a learner liked.

https://recsys-theta.vercel.app/Chapitre_3_Recommandation_Contenu.html

Nothing here comes from other learners, except the words that make a content stand out. A profile is
the weighted sum of the contents of a learner, in the same space as the contents; the score is their
cosine. Contents of the profile are not suggested: each resembles itself the most.

Without any content liked, the topics chosen at sign-up are the profile. Without topics either,
there is no list, and the fallback answers.
"""

from abc import abstractmethod
from bisect import bisect_left
from threading import local
from typing import Any, NamedTuple

import numpy as np
from numpy.typing import NDArray
from pydantic import Field, model_validator
from scipy.sparse import csr_array

from app.models import EventType
from app.recommenders.algorithms.popularity import INTEREST
from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import EVENT_TYPES, Dataset
from app.recommenders.features import (
    BlockParams,
    TextParams,
    blocks,
    compact,
    item_text,
    multi_hot,
    tf_idf,
    topic_text,
)
from app.recommenders.registry import register

Dense = NDArray[np.float64]

BAD_RATING = 2
MATRICES = ("items", "topics", "tagged", "history", "chosen")
# Below, a score is only a rounding error.
NOTHING = 1e-9
DAY = 86_400 * 1_000_000


def liked(data: Dataset, min_rating: int) -> csr_array:
    """How many signs of liking each content got from each learner: from 0 to 4.

    Finished, liked, kept, well rated. A content refused since then has none.
    """
    signs = (
        (data.counts(EventType.COMPLETE) > 0).astype(np.float64)
        + (data.likes > 0)
        + (data.favorites > 0)
        + (data.ratings >= min_rating)
    )
    return csr_array(signs - signs.multiply(rejected(data)))


def rejected(data: Dataset) -> csr_array:
    """1 for what a learner disliked, refused or rated 1 or 2. Not for what they never opened."""
    bad = data.ratings.copy()
    bad.data = (bad.data <= BAD_RATING).astype(np.float64)
    total = (data.likes < 0).astype(np.float64) + (data.not_interested > 0) + bad
    return csr_array((total > 0).astype(np.float64))


class Profile(NamedTuple):
    """What a list and its reasons need to know about one learner."""

    past: NDArray[np.int32]
    weights: Dense
    liked: csr_array  # the contents of `past`, one row each
    interests: Dense


class ContentBased(Recommender):
    family = "content"

    content_ids: list[str]
    titles: list[str]
    user_ids: list[str]
    items: csr_array  # one row per content
    topics: csr_array  # one row per topic, in the same space
    tagged: csr_array  # which topics each content really has
    history: csr_array  # weight of each content in the profile of each learner
    chosen: csr_array  # 1 for each topic chosen by each learner
    topic_weight: Dense  # one per learner
    _latest: local  # the profile of the learner being answered, one for each thread

    @abstractmethod
    def space(self, data: Dataset, topics: list[str], params: Any) -> tuple[csr_array, csr_array]:
        """Contents and topics as vectors."""

    @abstractmethod
    def weigh(self, data: Dataset, params: Any) -> csr_array:
        """Weight of each content in the profile of each learner, below 0 for what they rejected."""

    def weigh_topics(self, history: csr_array, params: Any) -> Dense:
        """Topics speak for those who liked nothing yet."""
        return np.asarray((history > 0).sum(axis=1) == 0, dtype=np.float64).ravel()

    def fit(self, data: Dataset, params: Any) -> None:
        self._latest = local()
        self.content_ids, self.user_ids = data.item_ids, data.user_ids
        self.titles = [item.title for item in data.items]
        names = sorted({topic for chosen in data.interests for topic in chosen})
        self.items, self.topics = compact(*self.space(data, names, params))
        self.tagged = multi_hot([item.tags for item in data.items], names)
        self.history = csr_array(self.weigh(data, params))
        self.history.eliminate_zeros()
        self.history.sort_indices()
        # Each has length 1, as the average of the topics of a learner is compared with contents.
        self.chosen = multi_hot(data.interests, names)
        self.topic_weight = self.weigh_topics(self.history, params)

    def _learner(self, user_id: str) -> int | None:
        position = bisect_left(self.user_ids, user_id)
        if position == len(self.user_ids) or self.user_ids[position] != user_id:
            return None
        return position

    def _past(self, learner: int) -> tuple[NDArray[np.int32], Dense]:
        """Contents of the profile, and their weights."""
        start, end = self.history.indptr[learner], self.history.indptr[learner + 1]
        return self.history.indices[start:end], self.history.data[start:end]

    @staticmethod
    def _topics_of(matrix: csr_array, row: int) -> NDArray[np.int32]:
        columns: NDArray[np.int32] = matrix.indices[matrix.indptr[row] : matrix.indptr[row + 1]]
        return columns

    def _interests(self, learner: int) -> Dense:
        """The topics as one vector of length 1, times their weight."""
        mine = self._topics_of(self.chosen, learner)
        total: Dense = np.asarray(self.topics[mine].sum(axis=0)).ravel()
        length = float(np.linalg.norm(total))
        return total * (self.topic_weight[learner] / length) if length > 0 else total

    def _profile(self, learner: int) -> Profile:
        """Kept until the thread answers another learner: each reason of a list needs it again."""
        if getattr(self._latest, "learner", None) == learner:
            kept: Profile = self._latest.profile
            return kept
        past, weights = self._past(learner)
        profile = Profile(past, weights, self.items[past], self._interests(learner))
        self._latest.learner, self._latest.profile = learner, profile
        return profile

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        learner = self._learner(user_id)
        if learner is None or n <= 0:
            return []
        past, weights, liked, interests = self._profile(learner)
        profile = interests + liked.T @ weights
        length = float(np.linalg.norm(profile))
        if length <= NOTHING:
            return []
        scores: Dense = self.items @ (profile / length)
        scores[scores <= NOTHING] = np.nan
        scores[past] = np.nan
        return best(self.content_ids, scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        learner = self._learner(user_id)
        if learner is not None:
            position = self.content_ids.index(content_id)
            content = self.items[[position]].toarray().ravel()
            past, weights, liked, interests = self._profile(learner)
            parts = (liked @ content) * weights
            from_topics = float(interests @ content)
            if len(parts) and parts.max() > max(from_topics, 0):
                return f"Similar to “{self.titles[past[int(parts.argmax())]]}”"
            mine = self._topics_of(self.chosen, learner)
            if np.isin(self._topics_of(self.tagged, position), mine).any():
                return "Matches your topics"
        return "Close to your topics"

    def get_state(self) -> State:
        state = {
            "content_ids": np.array(self.content_ids, dtype=str),
            "titles": np.array(self.titles, dtype=str),
            "user_ids": np.array(self.user_ids, dtype=str),
            "topic_weight": self.topic_weight,
        }
        for name in MATRICES:
            matrix: csr_array = getattr(self, name)
            state[f"{name}_data"] = matrix.data
            state[f"{name}_indices"] = matrix.indices
            state[f"{name}_indptr"] = matrix.indptr
            state[f"{name}_shape"] = np.array(matrix.shape)
        return state

    def set_state(self, state: State) -> None:
        self._latest = local()
        self.content_ids = state["content_ids"].tolist()
        self.titles = state["titles"].tolist()
        self.user_ids = state["user_ids"].tolist()
        self.topic_weight = state["topic_weight"]
        for name in MATRICES:
            parts = tuple(state[f"{name}_{part}"] for part in ("data", "indices", "indptr"))
            setattr(self, name, csr_array(parts, shape=tuple(state[f"{name}_shape"].tolist())))


class Threshold(Params):
    min_rating: int = Field(
        4, ge=1, le=5, description="Ratings from this one on mean that a content was liked."
    )


@register
class TagMultiHot(ContentBased):
    name = "tag_multi_hot"
    label = "Tags"
    description = "Contents with the same tags as those the learner liked."
    params_model = Threshold

    def space(
        self, data: Dataset, topics: list[str], params: Threshold
    ) -> tuple[csr_array, csr_array]:
        tags = sorted({tag for item in data.items for tag in item.tags} | set(topics))
        return (
            multi_hot([item.tags for item in data.items], tags),
            multi_hot([(topic,) for topic in topics], tags),
        )

    def weigh(self, data: Dataset, params: Threshold) -> csr_array:
        return (liked(data, params.min_rating) > 0).astype(np.float64)


class TextThreshold(TextParams, Threshold):
    pass


class TextBased(ContentBased):
    def space(
        self, data: Dataset, topics: list[str], params: TextParams
    ) -> tuple[csr_array, csr_array]:
        return tf_idf([item_text(i) for i in data.items], params, [topic_text(t) for t in topics])


@register
class TfIdf(TextBased):
    name = "tf_idf"
    label = "Words (TF-IDF)"
    description = "Contents described with the same words, rare words counting more."
    params_model = TextThreshold

    def weigh(self, data: Dataset, params: TextThreshold) -> csr_array:
        # Finished, kept and well rated says more than finished only.
        return liked(data, params.min_rating)


class RecencyParams(TextThreshold):
    half_life_days: float = Field(
        14, ge=0.5, le=365, description="After this many days, a content counts half as much."
    )


def last_seen(data: Dataset) -> csr_array:
    """When each learner last did something with each content, in microseconds."""
    events = data.events
    mask = np.isin(events.type, [i for i, type_ in enumerate(EVENT_TYPES) if type_ in INTEREST])
    learners, contents = data.shape
    pairs = events.user[mask].astype(np.int64) * max(contents, 1) + events.item[mask]
    # Oldest first: the first one from the end is the last one.
    unique, position = np.unique(pairs[::-1], return_index=True)
    at = events.at[mask][::-1][position].astype(np.float64)
    rows, columns = np.divmod(unique, max(contents, 1))
    return csr_array((at, (rows, columns)), shape=(learners, contents))


@register
class RecencyProfile(TextBased):
    name = "recency_profile"
    label = "Recent interests"
    description = "Like TF-IDF, but what the learner liked lately counts more."
    params_model = RecencyParams

    def weigh(self, data: Dataset, params: RecencyParams) -> csr_array:
        weights = liked(data, params.min_rating).tocoo()
        rows, columns = weights.coords
        seen = last_seen(data)
        at = np.asarray(seen[rows, columns]).ravel() if len(rows) else np.empty(0)
        # An opinion without any event has no date: as old as the oldest.
        at = np.where(at > 0, at, data.events.at.min() if len(data.events) else 0)
        # From the most recent of each learner: the same profile, without vanishing numbers.
        newest = np.zeros(data.shape[0])
        np.maximum.at(newest, rows, at)
        age = (newest[rows] - at) / DAY
        values = weights.data * np.exp2(-age / params.half_life_days)
        return csr_array((values, (rows, columns)), shape=data.shape)


class RocchioParams(TextThreshold):
    alpha: float = Field(1, ge=0, le=10, description="Weight of the topics chosen.")
    beta: float = Field(0.75, ge=0, le=10, description="Weight of the contents liked.")
    gamma: float = Field(0.25, ge=0, le=10, description="Weight of the contents rejected.")


def average(matrix: csr_array) -> csr_array:
    """Each row divided by its sum, so that a product with it is an average."""
    rows = csr_array(matrix, dtype=np.float64)
    sums = np.asarray(abs(rows).sum(axis=1)).ravel()
    repeated = np.repeat(np.where(sums > 0, sums, 1), np.diff(rows.indptr))
    return csr_array((rows.data / repeated, rows.indices, rows.indptr), shape=rows.shape)


@register
class Rocchio(TextBased):
    name = "rocchio"
    label = "Likes and dislikes (Rocchio)"
    description = "Toward the topics and contents liked, away from those rejected."
    params_model = RocchioParams

    def weigh(self, data: Dataset, params: RocchioParams) -> csr_array:
        positive = average(liked(data, params.min_rating) > 0)
        return csr_array(positive * params.beta - average(rejected(data)) * params.gamma)

    def weigh_topics(self, history: csr_array, params: RocchioParams) -> Dense:
        return np.full(history.shape[0], params.alpha, dtype=np.float64)


class BlockCombinationParams(BlockParams, Threshold):
    @model_validator(mode="after")
    def one_weight(self) -> "BlockCombinationParams":
        if self.text + self.tags + self.category <= 0:
            raise ValueError("at least one of text, tags and category must be above 0")
        return self


@register
class BlockCombination(ContentBased):
    name = "block_combination"
    label = "Words, tags and category"
    description = "Three comparisons in one, each with its weight."
    params_model = BlockCombinationParams

    def space(
        self, data: Dataset, topics: list[str], params: BlockCombinationParams
    ) -> tuple[csr_array, csr_array]:
        return blocks(data.items, params, topics)

    def weigh(self, data: Dataset, params: BlockCombinationParams) -> csr_array:
        return liked(data, params.min_rating)


class VideoSignalsParams(TextParams):
    complete: float = Field(2, ge=0, le=10, description="Weight of a video watched entirely.")
    rewatch: float = Field(0.5, ge=0, le=10, description="Added when it was played again later.")
    skip: float = Field(-1, ge=-10, le=0, description="Weight of a video left at once.")
    skip_below: float = Field(
        0.2, ge=0, le=1, description="Left at once: less than this share was watched."
    )


@register
class VideoSignals(TextBased):
    name = "video_signals"
    label = "Video signals"
    description = "From how videos were watched, without asking for any opinion."
    params_model = VideoSignalsParams

    def weigh(self, data: Dataset, params: VideoSignalsParams) -> csr_array:
        # The share of different seconds, so skipping to the end is not watching.
        kept = csr_array(data.completion, dtype=np.float64)
        kept.data = np.where(kept.data >= params.skip_below, kept.data, 0.0)
        played = csr_array((data.counts(EventType.PLAY) > 0).astype(np.float64))
        left = played - played.multiply(kept > 0)
        again = played_again(data)
        return average(
            csr_array(kept * params.complete + again * params.rewatch + left * params.skip)
        )


def played_again(data: Dataset) -> csr_array:
    """1 when a video was played after it was watched entirely, however many times."""
    events = data.events
    width = max(data.shape[1], 1)
    pairs = events.user.astype(np.int64) * width + events.item
    complete = events.type == EVENT_TYPES.index(EventType.COMPLETE)
    play = events.type == EVENT_TYPES.index(EventType.PLAY)
    # Oldest first, so the first completion of each pair comes first.
    done, position = np.unique(pairs[complete], return_index=True)
    done_at = events.at[complete][position]
    where = np.searchsorted(done, pairs[play])
    known = np.zeros(play.sum(), np.bool_)
    inside = where < len(done)
    known[inside] = (done[where[inside]] == pairs[play][inside]) & (
        events.at[play][inside] > done_at[where[inside]]
    )
    rows, columns = np.divmod(np.unique(pairs[play][known]), width)
    return csr_array((np.ones(len(rows)), (rows, columns)), shape=data.shape)
