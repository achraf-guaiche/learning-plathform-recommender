"""Popularity (chapter 2 of the course): what others do, the same list for everyone, or nearly.

https://recsys-theta.vercel.app/Chapitre_2_Baselines_Exploration_Recommandation.html

"Popularity" alone, as fallback and as the reference to beat, means `unique_learners`.
Contents without data have no score. Recent always means before the data cutoff, never before now.
"""

from abc import abstractmethod
from bisect import bisect_left
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import numpy as np
from numpy.typing import NDArray
from pydantic import Field
from scipy.sparse import csr_array

from app.models import EventType
from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import EVENT_TYPES, Dataset
from app.recommenders.registry import register

Scores = NDArray[np.float64]

# Signs of interest. Not dislikes, nor being shown a content.
INTEREST = (
    EventType.OPEN,
    EventType.PLAY,
    EventType.COMPLETE,
    EventType.PDF_VIEW,
    EventType.FAVORITE,
    EventType.LIKE,
)


def total(matrix: csr_array) -> Scores:
    """Sum for each content."""
    return np.asarray(matrix.sum(axis=0, dtype=np.float64)).ravel()


def only(known: NDArray[np.bool_], scores: Scores) -> Scores:
    """No score where nothing is known."""
    return np.where(known, scores, np.nan)


def shrunk(sums: Scores, counts: Scores, strength: float, reference: float) -> Scores:
    """Averages pulled toward the reference, strongly when there is little data."""
    seen = counts > 0
    scores = (sums + strength * reference) / np.where(seen, counts + strength, 1)
    return only(seen, scores)


def opens(data: Dataset) -> tuple[NDArray[np.int32], NDArray[np.float64]]:
    """Content and age in days of each visit."""
    events = data.events
    mask = events.type == EVENT_TYPES.index(EventType.OPEN)
    cutoff = (data.cutoff - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)
    return events.item[mask], (cutoff - events.at[mask]) / (86_400 * 1_000_000)


def count_between(data: Dataset, youngest: float, oldest: float) -> Scores:
    """Visits of each content, by age in days: above `youngest`, up to `oldest`."""
    item, age = opens(data)
    inside = (age > youngest) & (age <= oldest)
    return np.bincount(item[inside], minlength=len(data.items)).astype(np.float64)


class Ranking(Recommender):
    """One score for each content, whoever the learner is."""

    family = "popularity"

    content_ids: list[str]
    scores: Scores
    reason: str

    @abstractmethod
    def score(self, data: Dataset, params: Any) -> tuple[Scores, str]:
        """The scores, NaN without data, and the reason shown to the learner."""

    def fit(self, data: Dataset, params: Any) -> None:
        self.content_ids = data.item_ids
        self.scores, self.reason = self.score(data, params)

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        return best(self.content_ids, self.scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        return self.reason

    def get_state(self) -> State:
        return {
            "content_ids": np.array(self.content_ids, dtype=str),
            "scores": self.scores,
            "reason": np.array(self.reason),
        }

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.scores = state["scores"]
        self.reason = str(state["reason"])


# Volume


EVENT_REASONS = {
    "open": "Often opened",
    "play": "Often played",
    "complete": "Often watched to the end",
    "pdf_view": "Often read",
    "favorite": "Often added to favorites",
    "like": "Often liked",
}


class EventCountParams(Params):
    event_type: Literal["open", "play", "complete", "pdf_view", "favorite", "like"] = Field(
        "open", description="What is counted. The same learner can count several times."
    )


@register
class EventCount(Ranking):
    name = "event_count"
    label = "Event count"
    description = "The most opened, or played, or liked. One very active learner can weigh a lot."
    params_model = EventCountParams

    def score(self, data: Dataset, params: EventCountParams) -> tuple[Scores, str]:
        counts = total(data.counts(EventType(params.event_type)))
        return only(counts > 0, counts), EVENT_REASONS[params.event_type]


class NoParams(Params):
    pass


def interested(data: Dataset) -> csr_array:
    """1 where a learner showed interest in a content, however many times."""
    matrix = data.counts(*INTEREST)
    matrix.data[:] = 1
    return matrix


@register
class UniqueLearners(Ranking):
    name = "unique_learners"
    label = "Popularity (unique learners)"
    description = "How many different learners were interested. The reference to beat."
    params_model = NoParams

    def score(self, data: Dataset, params: NoParams) -> tuple[Scores, str]:
        learners = total(interested(data))
        return only(learners > 0, learners), "Popular with learners"


class WeightedEventsParams(Params):
    view: float = Field(1, ge=0, le=100, description="Weight of each time it was opened.")
    completion: float = Field(3, ge=0, le=100, description="Weight of each completed video.")
    favorite: float = Field(5, ge=0, le=100, description="Weight of each learner who kept it.")


@register
class WeightedEvents(Ranking):
    name = "weighted_events"
    label = "Weighted events"
    description = "Finishing or keeping a content says more than opening it."
    params_model = WeightedEventsParams

    def score(self, data: Dataset, params: WeightedEventsParams) -> tuple[Scores, str]:
        parts = [
            (params.view, total(data.counts(EventType.OPEN))),
            (params.completion, total(data.counts(EventType.COMPLETE))),
            # Today's favorites: adding and removing one several times counts once, or not at all.
            (params.favorite, total(data.favorites)),
        ]
        known = np.logical_or.reduce([counts > 0 for _, counts in parts])
        scores = np.sum([weight * counts for weight, counts in parts], axis=0)
        return only(known, scores), "Opened, finished or kept by many learners"


# Rates and averages


class SmoothedClickRateParams(Params):
    m: float = Field(200, ge=0, le=100_000, description="Views needed to trust its own rate.")
    p0: float = Field(0.05, ge=0, le=1, description="Rate expected before any data.")


@register
class SmoothedClickRate(Ranking):
    name = "smoothed_click_rate"
    label = "Smoothed click rate"
    description = "How often it is opened when suggested, with caution when it was rarely shown."
    params_model = SmoothedClickRateParams

    def score(self, data: Dataset, params: SmoothedClickRateParams) -> tuple[Scores, str]:
        shown = total(data.counts(EventType.IMPRESSION))
        # A click can arrive without its impression: a rate never passes 1.
        clicks = np.minimum(total(data.counts(EventType.CLICK)), shown)
        return shrunk(clicks, shown, params.m, params.p0), "Often chosen when suggested"


class BayesianAverageParams(Params):
    m: float = Field(20, ge=0, le=10_000, description="Ratings needed to trust its own average.")


@register
class BayesianAverage(Ranking):
    name = "bayesian_average"
    label = "Bayesian average"
    description = "Best rated, with few ratings pulled toward the average of the platform."
    params_model = BayesianAverageParams

    def score(self, data: Dataset, params: BayesianAverageParams) -> tuple[Scores, str]:
        sums = total(data.ratings)
        counts = np.bincount(data.ratings.indices, minlength=len(data.items)).astype(np.float64)
        average = sums.sum() / max(counts.sum(), 1)
        return shrunk(sums, counts, params.m, average), "Well rated by learners"

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        # Content ids are in order.
        position = bisect_left(self.content_ids, content_id)
        if position == len(self.content_ids) or self.content_ids[position] != content_id:
            return None
        score = float(self.scores[position])
        return None if np.isnan(score) else score


# Time


class SlidingWindowParams(Params):
    days: int = Field(30, ge=1, le=365, description="Only what happened in the last days counts.")


@register
class SlidingWindow(Ranking):
    name = "sliding_window"
    label = "Sliding window"
    description = "The most opened lately. What is older than the window is forgotten at once."
    params_model = SlidingWindowParams

    def score(self, data: Dataset, params: SlidingWindowParams) -> tuple[Scores, str]:
        counts = count_between(data, 0, params.days)
        names = {1: "today", 7: "this week", 30: "this month", 365: "this year"}
        when = names.get(params.days, f"in the last {params.days} days")
        return only(counts > 0, counts), f"Popular {when}"


class TimeDecayParams(Params):
    half_life_days: float = Field(
        7, ge=0.5, le=365, description="After this many days, opening it counts half as much."
    )


@register
class TimeDecay(Ranking):
    name = "time_decay"
    label = "Time decay"
    description = "The most opened, where old activity fades little by little."
    params_model = TimeDecayParams

    def score(self, data: Dataset, params: TimeDecayParams) -> tuple[Scores, str]:
        item, age = opens(data)
        size = len(data.items)
        scores = np.bincount(item, np.exp2(-age / params.half_life_days), minlength=size)
        return only(np.bincount(item, minlength=size) > 0, scores), "Popular recently"


class TrendingParams(Params):
    delta: float = Field(
        5, gt=0, le=1000, description="Added to both counts: higher needs more activity to rise."
    )
    days: int = Field(7, ge=1, le=180, description="Length of each of the two periods compared.")


@register
class Trending(Ranking):
    name = "trending"
    label = "Trending"
    description = "What is opened more than in the period just before."
    params_model = TrendingParams

    def score(self, data: Dataset, params: TrendingParams) -> tuple[Scores, str]:
        recent = count_between(data, 0, params.days)
        previous = count_between(data, params.days, 2 * params.days)
        growth = (recent + params.delta) / (previous + params.delta)
        return only(recent + previous > 0, growth), "More and more popular"

    def explain(self, user_id: str, content_id: str) -> str:
        score = self.scores[self.content_ids.index(content_id)]
        return self.reason if score > 1 else "Opened recently by learners"


# Groups


class SegmentBlendParams(Params):
    group_weight: float = Field(
        0.5, ge=0, le=1, description="0: everyone counts. 1: only learners with the same topics."
    )


@register
class SegmentBlend(Recommender):
    """A group is the learners who chose a topic. With several topics, their groups are averaged.

    Scores are shares of the learners of the group, not counts: a small group would be negligible
    beside everyone.
    """

    name = "segment_blend"
    family = "popularity"
    label = "Segment blend"
    description = "Popular with learners who chose the same topics, mixed with overall popularity."
    params_model = SegmentBlendParams

    content_ids: list[str]
    user_ids: list[str]
    everyone: Scores
    groups: Scores  # one row per topic
    member: NDArray[np.bool_]  # one row per learner, one column per topic
    group_weight: float

    def fit(self, data: Dataset, params: SegmentBlendParams) -> None:
        self.content_ids = data.item_ids
        self.user_ids = data.user_ids
        self.group_weight = params.group_weight
        matrix = interested(data)
        active = np.diff(matrix.indptr) > 0
        learners = total(matrix)
        self.everyone = only(learners > 0, learners / max(active.sum(), 1))
        topics = sorted({topic for chosen in data.interests for topic in chosen})
        member = np.array([[t in chosen for t in topics] for chosen in data.interests], np.bool_)
        member = member.reshape(len(data.user_ids), len(topics))
        # A topic whose learners did nothing yet says nothing.
        sizes = (member & active[:, None]).sum(axis=0)
        self.member = member[:, sizes > 0]
        counts = np.asarray(matrix.T @ self.member.astype(np.float64)).T
        self.groups = counts / sizes[sizes > 0][:, None]

    def _topics(self, user_id: str) -> NDArray[np.bool_]:
        # Not searchsorted, which would first turn the whole list into an array.
        position = bisect_left(self.user_ids, user_id)
        if position == len(self.user_ids) or self.user_ids[position] != user_id:
            return np.zeros(len(self.groups), np.bool_)
        row: NDArray[np.bool_] = self.member[position]
        return row

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        topics = self._topics(user_id)
        scores = self.everyone
        if topics.any():
            group = self.groups[topics].mean(axis=0)
            scores = self.group_weight * group + (1 - self.group_weight) * self.everyone
        return best(self.content_ids, scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        groups = self.groups[self._topics(user_id), self.content_ids.index(content_id)]
        if self.group_weight > 0 and groups.any():
            return "Popular with learners who chose the same topics"
        return "Popular with learners"

    def get_state(self) -> State:
        return {
            "content_ids": np.array(self.content_ids, dtype=str),
            "user_ids": np.array(self.user_ids, dtype=str),
            "everyone": self.everyone,
            "groups": self.groups,
            "member": self.member,
            "group_weight": np.array(self.group_weight),
        }

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.user_ids = state["user_ids"].tolist()
        self.everyone, self.groups = state["everyone"], state["groups"]
        self.member = state["member"]
        self.group_weight = float(state["group_weight"])
