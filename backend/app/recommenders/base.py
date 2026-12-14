from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, NamedTuple

import numpy as np
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict

from app.recommenders.dataset import Dataset

# What a trained model keeps. Plain arrays only, so that loading a file can never run code.
State = dict[str, NDArray[Any]]


class Params(BaseModel):
    """Settings of an algorithm. Each has a default and a description; numbers also have a range."""

    model_config = ConfigDict(
        extra="forbid", frozen=True, validate_default=True, allow_inf_nan=False
    )


class CannotLearn(Exception):
    """These settings do not work with this data. The message is written for the team."""


class Scored(NamedTuple):
    content_id: str
    score: float


class Recommender(ABC):
    """An algorithm trained offline, then read by the API."""

    name: ClassVar[str]  # never changes: saved configurations refer to it
    family: ClassVar[str]
    label: ClassVar[str]
    description: ClassVar[str]
    params_model: ClassVar[type[Params]]

    @abstractmethod
    def fit(self, data: Dataset, params: Any) -> None:
        """Learn from this data only. `params` is an instance of `params_model`."""

    @abstractmethod
    def recommend(self, user_id: str, n: int) -> list[Scored]:
        """Best first, at most n. Fewer, or none, rather than invented scores.

        The learner may be unknown to the model. Break ties by content id.
        """

    @abstractmethod
    def explain(self, user_id: str, content_id: str) -> str:
        """Why, in one sentence written for the learner."""

    def predict_rating(self, user_id: str, content_id: str) -> float | None:
        """From 1 to 5, or None for an algorithm that only ranks."""
        return None

    @abstractmethod
    def get_state(self) -> State:
        """Everything needed to recommend without training again."""

    @abstractmethod
    def set_state(self, state: State) -> None: ...


class BanditPolicy(ABC):
    """A policy that learns while serving."""

    @abstractmethod
    def select(self, arms: list[str], context: Mapping[str, Any]) -> str: ...

    @abstractmethod
    def update(self, arm: str, reward: float, context: Mapping[str, Any]) -> None: ...


def best(content_ids: Sequence[str], scores: NDArray[Any], n: int) -> list[Scored]:
    """The n highest scores, ties by content id. NaN means no score: the content is left out."""
    if n <= 0:
        return []
    known = np.flatnonzero(~np.isnan(scores))
    if len(known) > n:
        # Only these can be in the list: sorting thousands of contents for ten is slow.
        lowest = np.partition(scores[known], -n)[-n]
        known = known[scores[known] >= lowest]
    scored = [Scored(content_ids[i], float(scores[i])) for i in known.tolist()]
    return sorted(scored, key=lambda s: (-s.score, s.content_id))[:n]
