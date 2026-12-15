"""What every algorithm shares: how its scores become the list a learner sees."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from app.recommenders.base import Params

# Re-ranking looks at this many contents at once: enough for variety, and always fast.
WINDOW = 50


class ListOptions(Params):
    """Saved with each configuration, beside the settings of its algorithm."""

    top_n: int = Field(10, ge=1, le=50, description="Length of the list.")
    exclude_completed: bool = Field(True, description="Hide what the learner already finished.")
    diversity_lambda: float = Field(
        0.8, ge=0, le=1, description="1: best scores only. Lower: more varied topics."
    )
    max_per_category: int = Field(
        4, ge=1, le=50, description="At most this many contents of one category."
    )
    level_filter: Literal["same_or_next", "off"] = Field(
        "same_or_next",
        description="Never more than one level above what the learner finished. "
        "Easier contents only complete the list.",
    )
    fallback: Literal["popularity", "none"] = Field(
        "popularity",
        description="What completes a list that is too short. "
        "Popularity always answers when there is no working model.",
    )


@dataclass(frozen=True)
class Candidate:
    content_id: str
    score: float
    category: str
    tags: frozenset[str]


def similarity(one: frozenset[str], other: frozenset[str]) -> float:
    """Share of their tags that both have."""
    return len(one & other) / len(one | other) if one and other else 0.0


def pick(
    ranked: Sequence[Candidate], chosen: Sequence[Candidate], n: int, options: ListOptions
) -> list[Candidate]:
    """Complete `chosen` up to n, from `ranked`, best first: maximal marginal relevance.

    Each step takes the best mix of a good score and of tags unlike those already chosen.
    """
    result = list(chosen)
    taken = {c.content_id for c in result}
    per_category: dict[str, int] = {}
    for candidate in result:
        per_category[candidate.category] = per_category.get(candidate.category, 0) + 1
    remaining = [c for c in ranked if c.content_id not in taken]
    if not remaining:
        return result
    # Scores have any scale: bring them between 0 and 1.
    top, low = remaining[0].score, remaining[: WINDOW + 1][-1].score
    weight = options.diversity_lambda
    gained = {
        c.content_id: weight * ((max(c.score, low) - low) / (top - low) if top > low else 1.0)
        for c in remaining
    }
    closest = dict.fromkeys(gained, 0.0)
    compared = dict.fromkeys(gained, 0)  # how many of `result` are in `closest`

    def value(candidate: Candidate) -> float:
        key = candidate.content_id
        near = closest[key]
        for other in result[compared[key] :]:
            alike = similarity(candidate.tags, other.tags)
            if alike > near:
                near = alike
        closest[key], compared[key] = near, len(result)
        return gained[key] - (1 - weight) * near

    while len(result) < n:
        window = []
        for candidate in remaining:
            if per_category.get(candidate.category, 0) < options.max_per_category:
                window.append(candidate)
                if len(window) == WINDOW:
                    break
        if not window:
            break
        best = max(window, key=value)  # the first one of equals: the best ranked
        result.append(best)
        remaining.remove(best)
        per_category[best.category] = per_category.get(best.category, 0) + 1
    return result
