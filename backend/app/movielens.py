"""Measure every algorithm on MovieLens: python -m app.movielens ml-latest-small.zip

Writes the report on the standard output. Use scripts/movielens.sh, which also downloads the file.
"""

import argparse
import hashlib
import sys
from collections.abc import Sequence
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from app.recommenders import encoder, metrics, movielens, registry
from app.recommenders.base import CannotLearn
from app.recommenders.dataset import Dataset
from app.recommenders.metrics import Estimate
from app.recommenders.movielens import Ratings
from app.recommenders.options import ListOptions
from app.services import runs
from app.services.evaluation import (
    REFERENCES,
    SPLITS,
    Measured,
    Problem,
    check_no_future,
    measure,
    pose,
)

K = 10
# The simplest prediction of a rating: the others are compared with it.
RATED = "bayesian_average"
SPLIT = "70/15/15"
SEED = 42

INTRO = """# Algorithms measured on MovieLens

Made by `scripts/movielens.sh`. Do not edit: run it again.

MovieLens has ratings of movies by real people. It shows whether an algorithm works on real tastes,
not how good it would be for learning: movies are not courses, and people rate them, sometimes long
after watching.
"""

BY_DATE = """## Split by date

As on the platform: nobody's later ratings are used, whoever they are. It shows what people would
really have received. Most of them rate everything in one sitting, so few were known before.
"""

BY_PERSON = """## Split by person

For each person, algorithms learn from the oldest 70% of their own ratings. Everyone is known, so
the algorithms that follow the tastes of each person can be compared.

**Not comparable with the split by date, and easier than reality:** what is learned includes ratings
that other people gave later, such as which movies would become popular. Use it to compare
algorithms with each other, never to say how good one would be for learners. Ratings given in the
same second have no known order: they are cut by movie number.
"""

SWEEP = """## Settings compared

Split by person. The algorithms above use their default settings, which come from the examples of
the course. Here, other values are compared on the validation part. Only the best one of each
algorithm is then measured on the test part: choosing there would make it look better than it is.
"""

Settings = dict[str, str | int | float]

# What the specification asks to test.
SETTINGS: dict[str, list[Settings]] = {
    "user_knn": [
        {"similarity": similarity, "k": k}
        for similarity in ("pearson", "cosine")
        for k in (3, 5, 10, 20)
    ],
    "item_knn": [{"k": k} for k in (3, 5, 10, 20)],
    # 10,000 days: everything. MovieLens covers 22 years.
    "co_occurrence": [{"days": days} for days in (30, 90, 365, 3650, 10_000)],
    "implicit_similarity": [{"similarity": name} for name in ("cosine", "jaccard", "lift")],
    "truncated_svd": [{"k": k} for k in (3, 10, 32, 64, 128)],
    "sgd_factorization": [{"factors": factors} for factors in (3, 32, 64, 128)],
    "explicit_als": [{"factors": factors} for factors in (3, 32, 64, 128)],
    "implicit_als": [
        {"factors": 2},
        {"factors": 10},
        {"factors": 32},
        {"factors": 32, "alpha": 1},
        {"factors": 64},
        {"factors": 128},
    ],
    "pointwise_bce": [
        {"factors": 8},
        {"factors": 32},
        {"factors": 32, "contrasts": 4},
        {"factors": 64},
    ],
    "pairwise": [
        {"loss": "logistic", "factors": 8},
        {"loss": "logistic", "factors": 32},
        {"loss": "logistic", "factors": 64},
        {"loss": "hinge", "factors": 8},
        {"loss": "hinge", "factors": 32},
        {"loss": "hinge", "factors": 64},
        {"factors": 32, "regularization": 0.05},
    ],
}

LIMITS = """## How to read it

- The same lists, options and metrics as on the platform (`services/evaluation.py`), with the
  default settings of every algorithm, except in "Settings compared".
- **Gain** is the difference with Popularity on the same people, with its 95% interval. In bold:
  the interval excludes 0. With this many comparisons, one or two can do so by luck.
- **Known people** rated something before the training ended. The others are new: an algorithm
  knows nothing about them, and Popularity completes or makes their list.
  **Below 30 known people, these columns only give a hint.**
- **Fallback** is the share of lists completed by Popularity. An algorithm marked \\* gave no
  suggestion at all: MovieLens lacks what it needs (clicks, plays), or too little happened in its
  time window. Its line is Popularity's, and says nothing about it.
- **Predicted ratings:** only the algorithms that predict a rating, compared with the ratings
  given in the part. MAE is the average distance between the two, RMSE counts large mistakes
  more. Both are calculated for each person, then averaged: each person counts the same. A rating
  that cannot be predicted is left out; **Predicted** says how many were, on average for each
  person. The difference is calculated on the people for whom both algorithms predicted
  something. In bold: the interval excludes 0; below 0 is better.
- Relevant means rated 4 or more. A rating counts as opening the movie. Genres are the tags, and the
  first one is the category. There are no topics, dislikes, favorites nor watching time.
- A movie is in the catalog from the year after its release, or from its first rating.

## Source

F. Maxwell Harper and Joseph A. Konstan. 2015. The MovieLens Datasets: History and Context. ACM
Transactions on Interactive Intelligent Systems 5, 4: 19:1-19:19. https://doi.org/10.1145/2827872

GroupLens calls this version a development dataset: it can change, and is not meant for published
research. The fingerprint above tells which one was used. The University of Minnesota and GroupLens
do not endorse these results.
"""


def _interval(found: Estimate | None) -> str:
    if found is None:
        return ""
    if found.low is None or found.high is None:
        return f"{found.value:.3f}"
    return f"{found.value:.3f} [{found.low:.3f}, {found.high:.3f}]"


def _gain(found: Estimate | None) -> str:
    if found is None:
        return ""
    text = f"{found.value:+.3f}"
    if found.low is None or found.high is None:
        return text
    text += f" [{found.low:.3f}, {found.high:.3f}]"
    return f"**{text}**" if found.low > 0 or found.high < 0 else text


def _table(problem: Problem, measured: dict[str, Measured]) -> list[str]:
    reference = measured[REFERENCES[0].name].columns["ndcg", K]
    known = np.array([id_ not in problem.cold_learners for id_ in problem.learners])
    # When everyone is known, these columns would only repeat the others.
    some_new = not known.all()
    columns = {}
    for name, found in measured.items():
        ndcg = found.columns["ndcg", K]
        columns[name, "ndcg"], columns[name, "gain"] = ndcg, ndcg - reference
        # Not a number for new people: they are left out of the average.
        columns[name, "known"] = np.where(known, ndcg, np.nan)
        columns[name, "known gain"] = np.where(known, ndcg - reference, np.nan)
        columns[name, "recall"] = found.columns["recall", K]
        columns[name, "fallback"] = found.columns["fallback_rate", K]
    estimates = metrics.estimate(columns, SEED)

    header = ["Algorithm", f"NDCG@{K}", "Gain"]
    if some_new:
        header += [f"NDCG@{K}, known people", "Gain, known people"]
    header += [f"Recall@{K}", "Coverage", "Fallback"]
    lines = [f"| {' | '.join(header)} |", f"| {' | '.join(['---'] * len(header))} |"]
    best = sorted(measured, key=lambda name: (-estimates[name, "ndcg"].value, name))
    for name in best:
        algorithm, found = registry.get(name), measured[name]
        first = algorithm is REFERENCES[0]
        # Nobody received anything from it, so it cannot be judged.
        silent = found.own == 0
        shown = {id_ for ids in found.lists for id_ in ids}
        cells = [
            algorithm.label + (" \\*" if silent else ""),
            _interval(estimates[name, "ndcg"]),
            "" if first else _gain(estimates[name, "gain"]),
        ]
        if some_new:
            cells += [
                _interval(estimates.get((name, "known"))),
                "" if first else _gain(estimates.get((name, "known gain"))),
            ]
        cells += [
            f"{estimates[name, 'recall'].value:.3f}",
            f"{len(shown) / len(problem.catalog.infos):.1%}",
            f"{estimates[name, 'fallback'].value:.0%}",
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return lines


def _ratings_table(problem: Problem, measured: dict[str, Measured]) -> list[str]:
    predicting = {name: found.ratings for name, found in measured.items() if found.ratings}
    if not predicting:
        return []
    reference = predicting[RATED]["mae"]
    columns = {}
    for name, found in predicting.items():
        columns[name, "mae"], columns[name, "difference"] = found["mae"], found["mae"] - reference
        columns[name, "squared"] = found["mean_squared"]
        columns[name, "predicted"] = found["predicted"]
    estimates = metrics.estimate(columns, SEED)
    ratings = sum(len(given) for given in problem.ratings.values())
    lines = [
        "#### Predicted ratings",
        "",
        f"{len(problem.ratings)} people gave {ratings:,} ratings in it. Lower is better.",
        "",
        f"| Algorithm | MAE | Difference with {registry.get(RATED).label} | RMSE | Predicted |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name in sorted(predicting, key=lambda name: (estimates[name, "mae"].value, name)):
        cells = [
            registry.get(name).label,
            _interval(estimates[name, "mae"]),
            "" if name == RATED else _gain(estimates.get((name, "difference"))),
            _interval(metrics.root(estimates[name, "squared"])),
            f"{estimates[name, 'predicted'].value:.0%}",
        ]
        lines.append(f"| {' | '.join(cells)} |")
    return [*lines, ""]


def _measure_all(problem: Problem, title: str) -> list[str]:
    measured = {}
    for algorithm in (*REFERENCES, *(a for a in registry.all_algorithms() if a not in REFERENCES)):
        print(f"{title}: {algorithm.name}", file=sys.stderr)
        params, options = algorithm.params_model(), ListOptions()
        measured[algorithm.name] = measure(problem, algorithm, params, options, [K])
    return [*_table(problem, measured), "", *_ratings_table(problem, measured)]


def _learned_from(train: Dataset) -> str:
    return (
        f"Algorithms learned from {len(train.events):,} ratings by {len(train.user_ids):,} people"
    )


def _by_date(ratings: Ratings) -> list[str]:
    parts = movielens.parts(ratings, SPLITS[SPLIT])
    train = movielens.load(ratings, parts["validation"][0])
    check_no_future(train, parts["validation"][0])
    lines = [BY_DATE, f"{_learned_from(train)}, before {train.cutoff:%d %B %Y}.", ""]
    for part, (start, end) in parts.items():
        problem = pose(train, movielens.load_period(ratings, start, end))
        new, count = len(problem.cold_learners), len(problem.learners)
        lines += [
            f"### {part.capitalize()}: {start:%d %B %Y} to {end:%d %B %Y}",
            "",
            f"{count} people rated something new 4 or more, of whom **{count - new} known** and "
            f"{new} new. The catalog had {len(problem.catalog.infos):,} movies.",
            "",
            *_measure_all(problem, f"by date, {part}"),
        ]
    return lines


def _by_person(ratings: Ratings) -> list[str]:
    part = movielens.shares_by_person(ratings, SPLITS[SPLIT])
    train = movielens.load_by_person(ratings, part)
    lines = [BY_PERSON, f"{_learned_from(train)}.", ""]
    for which, name in enumerate(("validation", "test"), 1):
        problem = pose(train, movielens.period_by_person(ratings, part, which))
        lines += [
            f"### {name.capitalize()}: the {'next' if which == 1 else 'last'} 15% of each person",
            "",
            f"{len(problem.learners)} people rated something 4 or more in it. "
            f"The catalog had {len(problem.catalog.infos):,} movies.",
            "",
            *_measure_all(problem, f"by person, {name}"),
        ]
    return lines


def _ndcg(problem: Problem, name: str, values: Settings) -> NDArray[np.float64]:
    algorithm = registry.get(name)
    print(f"settings: {name} {values}", file=sys.stderr)
    params = algorithm.params_model.model_validate(values)
    return measure(problem, algorithm, params, ListOptions(), [K]).columns["ndcg", K]


def _settings(ratings: Ratings) -> list[str]:
    part = movielens.shares_by_person(ratings, SPLITS[SPLIT])
    train = movielens.load_by_person(ratings, part)
    problems = [pose(train, movielens.period_by_person(ratings, part, which)) for which in (1, 2)]
    popular = [_ndcg(problem, REFERENCES[0].name, {}) for problem in problems]

    def row(which: int, values: Settings, ndcg: NDArray[np.float64]) -> str:
        found = metrics.estimate({"ndcg": ndcg, "gain": ndcg - popular[which]}, SEED)
        shown = ", ".join(f"{key} {value}" for key, value in values.items())
        return f"| {shown} | {_interval(found['ndcg'])} | {_gain(found['gain'])} |"

    lines = [SWEEP]
    for name, choices in SETTINGS.items():
        validation = [_ndcg(problems[0], name, values) for values in choices]
        # The first of equals: the fewest neighbors.
        best = choices[int(np.argmax([ndcg.mean() for ndcg in validation]))]
        lines += [
            f"### {registry.get(name).label}",
            "",
            f"| Validation | NDCG@{K} | Gain |",
            "| --- | --- | --- |",
            *(row(0, values, ndcg) for values, ndcg in zip(choices, validation, strict=True)),
            "",
            f"| Best of them, on the test part | NDCG@{K} | Gain |",
            "| --- | --- | --- |",
            row(1, best, _ndcg(problems[1], name, best)),
            "",
        ]
    return lines


def report(path: Path) -> str:
    ratings = movielens.read(path)
    lines = [
        INTRO,
        f"{len(ratings.user_ids):,} people, {len(ratings.movies):,} movies, "
        f"{len(ratings.at):,} ratings. Split {SPLIT}, seed {SEED}.",
        "",
        f"File: `{path.name}`, SHA-256 `{hashlib.sha256(path.read_bytes()).hexdigest()}`  ",
        "Versions: " + ", ".join(f"{k} {v}" for k, v in sorted(runs.versions().items())),
        "",
        *_by_date(ratings),
        *_by_person(ratings),
        *_settings(ratings),
    ]
    return "\n".join([*lines, LIMITS])


def main(arguments: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="movielens", description="Measure on MovieLens.")
    parser.add_argument("archive", type=Path, help="ml-latest-small.zip, from GroupLens")
    # MovieLens never enters the database.
    encoder.store = encoder.MemoryStore()
    try:
        print(report(parser.parse_args(arguments).archive), end="")
    except (movielens.Unreadable, runs.Explained, CannotLearn) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
