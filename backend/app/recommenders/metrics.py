"""Numbers that say how good lists, or predicted ratings, are. Relevance is yes or no, and lists
are best first.

NaN means that a number has no meaning for a learner, who is then left out of its average.
"""

from collections.abc import Collection, Mapping, Sequence
from math import log2
from typing import NamedTuple

import numpy as np
from numpy.typing import NDArray

from app.recommenders.options import similarity

REPEATS = 1000
_AT_ONCE = 100


def precision(shown: Sequence[str], relevant: Collection[str], k: int) -> float:
    """A short list is not an excuse: empty places count as mistakes."""
    return sum(id_ in relevant for id_ in shown[:k]) / k


def recall(shown: Sequence[str], relevant: Collection[str], k: int) -> float:
    if not relevant:
        return np.nan
    return sum(id_ in relevant for id_ in shown[:k]) / len(relevant)


def ndcg(shown: Sequence[str], relevant: Collection[str], k: int) -> float:
    """1 when every place that could be relevant is, from the first one."""
    if not relevant:
        return np.nan
    gained = sum(1 / log2(i + 2) for i, id_ in enumerate(shown[:k]) if id_ in relevant)
    return gained / sum(1 / log2(i + 2) for i in range(min(k, len(relevant))))


def diversity(tags: Sequence[frozenset[str]]) -> float:
    """Average difference between two contents of the list: 1 when no tag is shared."""
    pairs = [1 - similarity(one, other) for i, one in enumerate(tags) for other in tags[i + 1 :]]
    return sum(pairs) / len(pairs) if pairs else np.nan


def self_information(interested: int, learners: int) -> float:
    """Bits of surprise: 0 for what everyone knows, 1 for what half of the learners know.

    One imaginary learner who knows everything keeps a content nobody opened from being infinite.
    """
    return -log2((interested + 1) / (learners + 1))


def mae(errors: NDArray[np.float64]) -> float:
    """Mean absolute error: how far predicted ratings are from the given ones, on average."""
    return float(np.abs(errors).mean()) if len(errors) else np.nan


def mean_squared(errors: NDArray[np.float64]) -> float:
    return float(np.square(errors).mean()) if len(errors) else np.nan


def rmse(errors: NDArray[np.float64]) -> float:
    """Root mean squared error: like MAE, but a large error counts more than two small ones."""
    return float(np.sqrt(mean_squared(errors)))


class Estimate(NamedTuple):
    value: float
    low: float | None
    high: float | None
    learners: int


def estimate[K](
    columns: Mapping[K, NDArray[np.float64]], seed: int, repeats: int = REPEATS
) -> dict[K, Estimate]:
    """Averages with their 95% bootstrap intervals. Each column has one value per learner.

    Learners are drawn again, with replacement. Every column uses the same draws, so that two
    algorithms are always compared on the same learners.
    """
    if not columns:
        return {}
    values = np.column_stack(list(columns.values()))
    known = ~np.isnan(values)
    filled = np.where(known, values, 0.0)
    counts = known.sum(axis=0)
    size = len(values)
    rng = np.random.default_rng(seed)
    averages = []
    for start in range(0, repeats, _AT_ONCE):
        draws = min(_AT_ONCE, repeats - start)
        # How many times each learner is drawn.
        drawn = rng.multinomial(size, np.full(size, 1 / size), size=draws).astype(np.float64)
        with np.errstate(invalid="ignore"):  # none of the learners drawn has this number
            averages.append((drawn @ filled) / (drawn @ known.astype(np.float64)))
    all_averages = np.concatenate(averages)
    result = {}
    for i, key in enumerate(columns):
        count = int(counts[i])
        if count == 0:
            continue
        value = float(filled[:, i].sum() / count)
        low = high = None
        if count > 1:
            limits = np.nanpercentile(all_averages[:, i], [2.5, 97.5])
            low, high = (round(float(limit), 6) for limit in limits)
        result[key] = Estimate(round(value, 6), low, high, count)
    return result


def root(found: Estimate) -> Estimate:
    """RMSE from an average of mean squared errors. The root keeps the order, so the limits of the
    interval are the roots of its limits."""
    low, high = (
        None if limit is None else round(limit**0.5, 6) for limit in (found.low, found.high)
    )
    return Estimate(round(found.value**0.5, 6), low, high, found.learners)
