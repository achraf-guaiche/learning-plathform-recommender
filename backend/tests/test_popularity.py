"""The nine algorithms of chapter 2, after Random. Values marked "course" are its own examples:

https://recsys-theta.vercel.app/Chapitre_2_Baselines_Exploration_Recommandation.html
"""

from dataclasses import replace
from datetime import timedelta
from typing import Any

import numpy as np
import pytest
from scipy.sparse import csr_array

from app.models import EventType
from app.recommenders import artifact, registry
from app.recommenders.base import Recommender
from app.recommenders.dataset import EVENT_TYPES, Dataset, Events
from tests.test_recommenders import small_dataset

# Learner, content, type, age in days, and value for what can be switched off.
Row = tuple[int, int, str, float] | tuple[int, int, str, float, float]


def history(*rows: Row, learners: int = 4, contents: int = 4, **rest: Any) -> Dataset:
    """Only these events, on contents c00, c01… by learners u00, u01…"""
    data = small_dataset(users=learners, items=contents)
    empty = csr_array((learners, contents), dtype=np.float32)
    codes = [type_.value for type_ in EVENT_TYPES]
    rows = tuple(sorted(rows, key=lambda row: -row[3]))
    at = [int((data.cutoff - timedelta(days=row[3])).timestamp() * 1_000_000) for row in rows]
    events = Events(
        user=np.array([row[0] for row in rows], dtype=np.int32),
        item=np.array([row[1] for row in rows], dtype=np.int32),
        type=np.array([codes.index(row[2]) for row in rows], dtype=np.int8),
        value=np.array([row[4] if len(row) == 5 else np.nan for row in rows], dtype=np.float32),
        at=np.array(at, dtype=np.int64),
    )
    unknown = {"completion", "ratings", "likes", "favorites", "not_interested"} - rest.keys()
    return replace(data, events=events, **dict.fromkeys(unknown, empty), **rest)


def fitted(name: str, data: Dataset, **params: Any) -> Recommender:
    algorithm = registry.get(name)
    model = algorithm()
    model.fit(data, algorithm.params_model.model_validate(params))
    # What learners get comes from a saved model: test that one.
    return artifact.load(artifact.dump(model))


def scores(model: Recommender, user: str = "u00") -> dict[str, float]:
    return {s.content_id: round(s.score, 4) for s in model.recommend(user, 100)}


def many(count: int, content: int, type_: str, age: float = 1) -> list[Row]:
    return [(0, content, type_, age)] * count


def test_the_ten_algorithms_of_the_chapter_with_their_defaults() -> None:
    found = {
        a.name: a.params_model().model_dump()
        for a in registry.all_algorithms()
        if a.family in ("baseline", "popularity")
    }
    assert found == {
        "random": {"seed": 42},
        "event_count": {"event_type": "open"},
        "unique_learners": {},
        "weighted_events": {"view": 1, "completion": 3, "favorite": 5},
        "smoothed_click_rate": {"m": 200, "p0": 0.05},
        "bayesian_average": {"m": 20},
        "sliding_window": {"days": 30},
        "time_decay": {"half_life_days": 7},
        "trending": {"delta": 5, "days": 7},
        "segment_blend": {"group_weight": 0.5},
    }


# Volume


def test_event_count_and_unique_learners_answer_different_questions() -> None:
    # Section 3 of the course: a hundred visits by one person, or by a hundred people.
    data = history(
        *many(5, 0, "open"),
        (1, 1, "open", 1),
        (2, 1, "play", 1),
        (3, 1, "pdf_view", 1, 4),
        (1, 2, "dislike", 1, 1),
        (1, 2, "impression", 1, 1),
        (1, 3, "like", 2, 1),
        (1, 3, "like", 1, 0),  # switched off
    )
    assert scores(fitted("event_count", data)) == {"c00": 5, "c01": 1}
    assert scores(fitted("event_count", data, event_type="play")) == {"c01": 1}
    assert scores(fitted("unique_learners", data)) == {"c01": 3, "c00": 1, "c03": 1}


def test_weighted_events() -> None:
    favorites = csr_array(np.array([[0, 1, 0, 0], [0, 1, 0, 0]], dtype=np.float32))
    data = history(
        *many(4, 0, "open"),
        (0, 0, "complete", 1),
        # Added, removed and added again: the two learners who keep it today count once each.
        (0, 1, "favorite", 3, 1),
        (0, 1, "favorite", 2, 0),
        (0, 1, "favorite", 1, 1),
        (1, 2, "play", 1),
        learners=2,
        favorites=favorites,
    )
    assert scores(fitted("weighted_events", data)) == {"c01": 10, "c00": 7}
    weights = {"view": 2, "completion": 0, "favorite": 0}
    assert scores(fitted("weighted_events", data, **weights)) == {"c00": 8, "c01": 0}


# Rates and averages


def test_smoothed_click_rate_gives_the_values_of_the_course() -> None:
    shown = {0: (10_000, 400), 1: (1_000, 90), 2: (20, 4)}
    rows = [
        row
        for content, (impressions, clicks) in shown.items()
        for row in many(impressions, content, "impression") + many(clicks, content, "click")
    ]
    model = fitted("smoothed_click_rate", history(*rows))
    # Course: B 8.33%, C 6.36%, A 4.02%. The fourth was never shown: no score.
    assert scores(model) == {"c01": 0.0833, "c02": 0.0636, "c00": 0.0402}
    raw = fitted("smoothed_click_rate", history(*rows), m=0)
    assert scores(raw) == {"c02": 0.2, "c01": 0.09, "c00": 0.04}


def test_a_click_without_its_impression_never_passes_100_percent() -> None:
    data = history(*many(1, 0, "impression"), *many(3, 0, "click"), *many(3, 1, "click"))
    assert scores(fitted("smoothed_click_rate", data, m=0)) == {"c00": 1}


def rated() -> Dataset:
    """The three courses of section 5. D brings the average of all ratings to 3.5, as there."""
    columns = [[5] * 2, [4] * 100 + [5] * 100, [4] * 24 + [5] * 6, [1] * 89 + [2]]
    ratings = np.zeros((200, 5), dtype=np.float32)
    for content, values in enumerate(columns):
        ratings[: len(values), content] = values
    return history(learners=200, contents=5, ratings=csr_array(ratings))


def test_bayesian_average_gives_the_values_of_the_course() -> None:
    model = fitted("bayesian_average", rated())
    found = scores(model)
    # Course: B 4.409, C 3.920, A 3.636.
    assert list(found)[:3] == ["c01", "c02", "c00"]
    assert (found["c01"], found["c02"], found["c00"]) == (4.4091, 3.92, 3.6364)
    # The course gives an unrated item the average; here, no data means no score.
    assert "c04" not in found
    assert model.predict_rating("anyone", "c02") == pytest.approx(3.92)
    assert model.predict_rating("anyone", "c04") is None
    assert model.predict_rating("anyone", "other") is None
    assert model.predict_rating("anyone", "zzz") is None


@pytest.mark.parametrize(("m", "first"), [(0, "c00"), (1, "c00"), (1.1, "c01"), (100, "c01")])
def test_b_passes_a_above_the_threshold_of_the_course(m: float, first: str) -> None:
    # Solved exercise: m > 200 / 197, about 1.015.
    assert next(iter(scores(fitted("bayesian_average", rated(), m=m)))) == first


# Time


def test_sliding_window_stops_at_its_edge() -> None:
    data = history(*many(9, 0, "open", 30.01), *many(2, 1, "open", 30), (0, 2, "open", 0.01))
    assert scores(fitted("sliding_window", data)) == {"c01": 2, "c02": 1}
    assert scores(fitted("sliding_window", data, days=31)) == {"c00": 9, "c01": 2, "c02": 1}


@pytest.mark.parametrize(
    ("half_life", "expected"),
    [(7, {"c01": 40.758, "c00": 30}), (9, {"c01": 1, "c00": 1}), (10, {"c00": 1, "c01": 1})],
)
def test_time_decay_gives_the_values_of_the_course(
    half_life: float, expected: dict[str, float]
) -> None:
    # 120 events 14 days ago, 45 events 1 day ago. Above about 9.19 days, A passes B.
    data = history(*many(120, 0, "open", 14), *many(45, 1, "open", 1))
    ranked = fitted("time_decay", data, half_life_days=half_life).recommend("u00", 5)
    assert [s.content_id for s in ranked] == list(expected)
    if half_life == 7:
        assert {s.content_id: round(s.score, 3) for s in ranked} == expected


def test_trending_compares_two_periods() -> None:
    data = history(
        *many(4, 0, "open", 2),
        *many(1, 0, "open", 9),
        *many(50, 1, "open", 2),
        *many(50, 1, "open", 9),
        *many(10, 2, "open", 13.9),
        *many(10, 3, "open", 14.1),  # before both periods
    )
    model = fitted("trending", data)
    assert scores(model) == {"c00": 1.5, "c01": 1, "c02": 0.3333}
    assert model.explain("u00", "c00") == "More and more popular"
    assert model.explain("u00", "c01") != "More and more popular"


@pytest.mark.parametrize("name", ["sliding_window", "time_decay", "trending"])
def test_recent_is_measured_from_the_cutoff(name: str) -> None:
    rows = [(0, 0, "open", 2.0), (0, 1, "open", 9.0), (1, 1, "open", 1.0)]
    now = history(*rows)
    years = timedelta(days=3000)
    moved = replace(
        now,
        cutoff=now.cutoff - years,
        events=replace(now.events, at=now.events.at - int(years.total_seconds() * 1_000_000)),
    )
    assert scores(fitted(name, now)) == scores(fitted(name, moved)) != {}


# Groups


def grouped() -> Dataset:
    """u00 and u01 chose design; u02 and u03 programming; u04 both; u05 nothing; u06 is inactive."""
    design, programming = ("design",), ("programming",)
    topics: list[tuple[str, ...]] = [design, design, programming, programming]
    topics += [(*design, *programming), (), ("history",)]
    return history(
        (0, 0, "open", 1),
        *many(50, 0, "play"),  # one person counts once
        (1, 0, "open", 1),
        (2, 1, "open", 1),
        (3, 1, "open", 1),
        (3, 2, "open", 1),
        (5, 1, "open", 1),
        learners=7,
        interests=topics,
    )


def test_segment_blend_mixes_shares_of_learners() -> None:
    # Five active learners: c00 2/5, c01 3/5, c02 1/5.
    # Design: c00 2/2. Programming: c01 2/2, c02 1/2.
    model = fitted("segment_blend", grouped())
    assert scores(model, "u00") == {"c00": 0.7, "c01": 0.3, "c02": 0.1}
    assert scores(model, "u02") == {"c01": 0.8, "c02": 0.35, "c00": 0.2}
    assert scores(model, "u04") == {"c01": 0.55, "c00": 0.45, "c02": 0.225}
    assert model.explain("u00", "c00") == "Popular with learners who chose the same topics"
    assert model.explain("u00", "c01") == "Popular with learners"


@pytest.mark.parametrize("user", ["u05", "u06", "unknown", "zzz"])
def test_without_a_useful_group_everyone_counts(user: str) -> None:
    model = fitted("segment_blend", grouped())
    assert scores(model, user) == {"c01": 0.6, "c00": 0.4, "c02": 0.2}
    assert model.explain(user, "c01") == "Popular with learners"


def test_the_group_weight_goes_from_everyone_to_the_group_only() -> None:
    everyone = fitted("segment_blend", grouped(), group_weight=0)
    assert scores(everyone, "u00") == {"c01": 0.6, "c00": 0.4, "c02": 0.2}
    assert everyone.explain("u00", "c00") == "Popular with learners"
    group = fitted("segment_blend", grouped(), group_weight=1)
    assert scores(group, "u00") == {"c00": 1, "c01": 0, "c02": 0}


# All of them


@pytest.mark.parametrize("algorithm", registry.all_algorithms(), ids=lambda a: a.name)
def test_contents_without_data_have_no_score(algorithm: type[Recommender]) -> None:
    if algorithm.family == "popularity":
        assert fitted(algorithm.name, history()).recommend("u00", 5) == []


def test_interest_never_includes_being_shown_or_disliking() -> None:
    from app.recommenders.algorithms.popularity import INTEREST

    refused = {EventType.IMPRESSION, EventType.DISLIKE, EventType.NOT_INTERESTED}
    assert not refused & set(INTEREST)
