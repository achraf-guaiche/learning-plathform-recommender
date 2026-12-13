"""Baselines (chapter 2 of the course). See popularity.py for the others of this chapter."""

import hashlib

import numpy as np
from pydantic import Field

from app.recommenders.base import Params, Recommender, Scored, State, best
from app.recommenders.dataset import Dataset
from app.recommenders.registry import register


class RandomParams(Params):
    seed: int = Field(42, ge=0, le=2**31, description="Another seed gives another order.")


@register
class Random(Recommender):
    name = "random"
    family = "baseline"
    label = "Random"
    description = "Every item has the same chance. The control: a useful algorithm must beat it."
    params_model = RandomParams

    content_ids: list[str]
    seed: int

    def fit(self, data: Dataset, params: RandomParams) -> None:
        self.content_ids = data.item_ids
        self.seed = params.seed

    def recommend(self, user_id: str, n: int) -> list[Scored]:
        # A different order for each learner, always the same for one of them.
        # Not hash(): it changes at each start of Python.
        learner = int.from_bytes(hashlib.sha256(user_id.encode()).digest()[:8])
        scores = np.random.default_rng([self.seed, learner]).random(len(self.content_ids))
        return best(self.content_ids, scores, n)

    def explain(self, user_id: str, content_id: str) -> str:
        return "Picked at random"

    def get_state(self) -> State:
        return {"content_ids": np.array(self.content_ids, dtype=str), "seed": np.array(self.seed)}

    def set_state(self, state: State) -> None:
        self.content_ids = state["content_ids"].tolist()
        self.seed = int(state["seed"])
