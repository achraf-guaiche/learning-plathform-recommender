"""Offline evaluation: what would each algorithm have suggested, and what did learners do then?

The activity is cut in three parts, in the order of time. Algorithms learn from the first one only.
Lists are made for the start of the part that is measured, with the code that makes real ones, and
compared with what learners finished, kept or rated well during that part. The algorithms that
predict ratings are also compared with the ratings given during that part.

Limits of what the database keeps: see recommenders/dataset.py. Also, a video skipped to its end is
"finished" for the website, but not here: only its current state is known, not since when.
"""

import logging
import time
import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
from numpy.typing import NDArray
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, selectinload

from app.models import (
    AlgorithmConfig,
    EvaluationConfig,
    EvaluationResult,
    EvaluationRun,
    RunStatus,
)
from app.recommenders import dataset, metrics, registry
from app.recommenders.algorithms.baselines import Random
from app.recommenders.algorithms.popularity import INTEREST, UniqueLearners, interested, total
from app.recommenders.base import Recommender, Scored
from app.recommenders.dataset import Dataset, Period
from app.recommenders.listing import LEVELS, Info, Listing, allowed_levels
from app.recommenders.options import ListOptions
from app.services import runs

logger = logging.getLogger(__name__)

# Shares of the activity before validation and before test.
SPLITS = {"70/15/15": (0.70, 0.85), "60/20/20": (0.60, 0.80)}
GOOD_RATING = 4
REFERENCES: tuple[type[Recommender], ...] = (UniqueLearners, Random)
# Compared with Popularity, learner by learner.
GAINS = {"precision", "recall", "ndcg", "cold_item_recall", "cold_learner_recall"}
# For each learner: absolute and squared errors, and the share of their ratings predicted.
RATINGS = ("mae", "mean_squared", "predicted")


class UnknownConfig(Exception):
    pass


class Busy(Exception):
    """Another evaluation is waiting or running."""


class TestAlreadyUsed(Exception):
    """Choosing options on the test part would make its results too good."""

    __test__ = False  # not a test class, whatever pytest thinks

    def __init__(self, labels: Sequence[str]) -> None:
        super().__init__(", ".join(labels))


class FutureLeak(runs.Explained):
    pass


# Asking


def _enqueue(run_id: uuid.UUID) -> None:
    runs.enqueue("app.jobs.evaluate", run_id)


def _label(config: AlgorithmConfig) -> str:
    return f"{config.algorithm} v{config.version}"


def request(
    db: Session,
    config_ids: Sequence[uuid.UUID],
    created_by: uuid.UUID,
    *,
    part: str,
    split: str,
    k: Sequence[int],
    seed: int,
    data_cutoff: datetime | None = None,
) -> EvaluationRun:
    # Two requests together must not both open the test part of the same configuration.
    db.execute(select(func.pg_advisory_xact_lock(func.hashtext("evaluation:request"))))
    configs = db.scalars(select(AlgorithmConfig).where(AlgorithmConfig.id.in_(config_ids))).all()
    if len(configs) < len(set(config_ids)):
        raise UnknownConfig
    if part == "test":
        # A failed evaluation showed nothing.
        used = db.scalars(
            select(EvaluationConfig.config_id)
            .join(EvaluationRun, EvaluationRun.id == EvaluationConfig.run_id)
            .where(
                EvaluationConfig.config_id.in_(config_ids),
                EvaluationRun.part == "test",
                EvaluationRun.status != RunStatus.FAILED,
            )
        ).all()
        if used:
            raise TestAlreadyUsed(sorted(_label(c) for c in configs if c.id in used))
    run_id = db.scalar(
        insert(EvaluationRun)
        .values(
            part=part,
            split=split,
            k=sorted(set(k)),
            seed=seed,
            data_cutoff=data_cutoff or datetime.now(UTC),
            created_by=created_by,
        )
        .on_conflict_do_nothing()
        .returning(EvaluationRun.id)
    )
    if run_id is None:
        db.rollback()
        raise Busy
    db.add_all(EvaluationConfig(run_id=run_id, config_id=config.id) for config in configs)
    db.commit()
    # If this fails, the row stays and maintain() queues it later.
    _enqueue(run_id)
    return find(db, run_id) or db.get_one(EvaluationRun, run_id)


def find(db: Session, run_id: uuid.UUID) -> EvaluationRun | None:
    return db.scalar(
        select(EvaluationRun)
        .where(EvaluationRun.id == run_id)
        .options(selectinload(EvaluationRun.configs))
        .execution_options(populate_existing=True)
    )


def results(db: Session, run_id: uuid.UUID) -> list[EvaluationResult]:
    ordered = select(EvaluationResult).where(EvaluationResult.run_id == run_id)
    return list(db.scalars(ordered.order_by(EvaluationResult.id)))


def maintain(db: Session, now: datetime | None = None) -> None:
    runs.maintain(db, EvaluationRun, _enqueue, now or datetime.now(UTC))


# The question


@dataclass
class _Learner:
    finished: set[str] = field(default_factory=set)
    refused: set[str] = field(default_factory=set)
    known: set[str] = field(default_factory=set)  # already relevant before the part starts
    relevant: set[str] = field(default_factory=set)  # the answer, to be found by the algorithms


@dataclass(frozen=True)
class _Catalog:
    infos: dict[str, Info]

    def describe(self, ids: Sequence[str]) -> dict[str, Info]:
        return {id_: self.infos[id_] for id_ in ids if id_ in self.infos}

    def count_categories(self) -> int:
        return len({info.category for info in self.infos.values()})


@dataclass(frozen=True)
class Problem:
    """The same for every algorithm compared."""

    train: Dataset
    catalog: _Catalog
    popular: list[Scored]
    surprise: dict[str, float]
    learners: dict[str, _Learner]  # only those with something to find
    ratings: dict[str, dict[str, float]]  # given during the part, by learner, then content
    simulated: dict[str, bool]
    cold_items: set[str]
    cold_learners: set[str]
    data: dict[str, Any]


def check_no_future(train: Dataset, end: datetime) -> None:
    """A mistake in the loading would give wonderful results: stop instead."""
    limit = (end - datetime(1970, 1, 1, tzinfo=UTC)) // timedelta(microseconds=1)
    if train.cutoff > end or (len(train.events) and int(train.events.at.max()) >= limit):
        raise FutureLeak("The training part contains later activity. Nothing was measured.")


def _answers(period: Period) -> dict[str, _Learner]:
    learners: dict[str, _Learner] = defaultdict(_Learner)
    favorites: dict[tuple[str, str], tuple[bool, bool]] = {}  # at the start, at the end
    for outcome in period.outcomes:
        learner, item = learners[outcome.user_id], outcome.content_id
        before = outcome.at < period.start
        on = outcome.value > 0
        match outcome.kind:
            case "complete":
                (learner.known if before else learner.relevant).add(item)
                if before:
                    learner.finished.add(item)
            case "rating" if outcome.value >= GOOD_RATING:
                (learner.known if before else learner.relevant).add(item)
            case "favorite":
                first, _ = favorites.get((outcome.user_id, item), (False, False))
                favorites[outcome.user_id, item] = (on if before else first, on)
            case "not_interested" if before:
                learner.refused.add(item)
    for (user_id, item), (at_start, at_end) in favorites.items():
        if at_start:
            learners[user_id].known.add(item)
        elif at_end:
            learners[user_id].relevant.add(item)
    for learner in learners.values():
        learner.relevant -= learner.known
    return learners


def _ratings(period: Period) -> dict[str, dict[str, float]]:
    """The ratings given during the part. There is one for each learner and content."""
    given: dict[str, dict[str, float]] = defaultdict(dict)
    for outcome in period.outcomes:
        if (
            outcome.kind == "rating"
            and outcome.at >= period.start
            and outcome.user_id in period.simulated
        ):
            given[outcome.user_id][outcome.content_id] = outcome.value
    return dict(sorted(given.items()))


def prepare(db: Session, run: EvaluationRun) -> Problem:
    moments = dataset.boundaries(db, run.data_cutoff, SPLITS[run.split], INTEREST)
    if len(moments) != 2 or not moments[0] < moments[1]:
        raise runs.Explained("Not enough activity to cut it in three parts.")
    train_end, test_start = moments
    start, end = (
        (train_end, test_start) if run.part == "validation" else (test_start, run.data_cutoff)
    )
    train = dataset.load(db, train_end)
    check_no_future(train, train_end)
    return pose(train, dataset.load_period(db, start, end))


def pose(train: Dataset, period: Period) -> Problem:
    """The same question for every algorithm, wherever the data comes from."""
    infos = {
        item.id: Info(item.category, LEVELS.index(item.level), frozenset(item.tags))
        for item in period.items
    }
    matrix = interested(train)
    counts = dict(zip(train.item_ids, total(matrix).astype(int).tolist(), strict=True))
    active = np.diff(matrix.indptr) > 0
    warm = {id_ for id_, is_active in zip(train.user_ids, active, strict=True) if is_active}
    # As services/recommendations.py does: what nobody opened comes last, the newest first.
    newest = sorted(period.items, key=lambda item: item.id)
    newest.sort(key=lambda item: item.published_at or train.cutoff, reverse=True)
    newest.sort(key=lambda item: counts.get(item.id, 0), reverse=True)

    learners, unavailable = {}, 0
    for user_id, learner in sorted(_answers(period).items()):
        if user_id not in period.simulated:
            continue
        # Published during this part: no list made at its start could contain it.
        missing = {id_ for id_ in learner.relevant if id_ not in infos}
        unavailable += len(missing)
        learner.relevant -= missing
        if learner.relevant:
            learners[user_id] = learner
    if not learners:
        raise runs.Explained("Nobody finished, kept or rated well anything new in this part.")
    simulated = sum(period.simulated[id_] for id_ in learners)
    cold_items = {id_ for id_ in infos if not counts.get(id_)}
    cold_learners = {id_ for id_ in learners if id_ not in warm}
    ratings = _ratings(period)
    return Problem(
        train=train,
        catalog=_Catalog(infos),
        popular=[Scored(item.id, float(counts.get(item.id, 0))) for item in newest],
        surprise={id_: metrics.self_information(counts.get(id_, 0), len(warm)) for id_ in infos},
        learners=learners,
        ratings=ratings,
        simulated=period.simulated,
        cold_items=cold_items,
        cold_learners=cold_learners,
        data={
            "train_end": train.cutoff.isoformat(),
            "start": period.start.isoformat(),
            "end": period.end.isoformat(),
            "learners": len(learners),
            "simulated_learners": simulated,
            "cold_learners": len(cold_learners),
            "relevant": sum(len(learner.relevant) for learner in learners.values()),
            "unavailable": unavailable,
            "raters": len(ratings),
            "ratings": sum(len(given) for given in ratings.values()),
            "items": len(infos),
            "cold_items": len(cold_items),
            "train": train.summary(),
        },
    )


# The measures


@dataclass
class Measured:
    """`columns` have one value for each learner, in the order of the problem."""

    columns: dict[tuple[str, int], NDArray[np.float64]]
    # One value for each learner of `Problem.ratings`; empty when no rating was predicted.
    ratings: dict[str, NDArray[np.float64]]
    lists: list[list[str]]
    costs: dict[str, float]
    own: int  # contents suggested by the algorithm itself, not by the fallback


def measure(
    problem: Problem,
    algorithm: type[Recommender],
    params: Any,
    options: ListOptions,
    lengths: Sequence[int],
) -> Measured:
    started = time.perf_counter()
    model = algorithm()
    model.fit(problem.train, params)
    fit_s = time.perf_counter() - started

    lists, added, seconds = [], [], []
    for user_id, learner in problem.learners.items():
        started = time.perf_counter()
        hidden = learner.refused | (learner.finished if options.exclude_completed else set())
        done = [
            problem.catalog.infos[id_].level
            for id_ in learner.finished
            if id_ in problem.catalog.infos
        ]
        levels = allowed_levels(options, max(done, default=None))
        listing = Listing(problem.catalog, max(lengths), options, hidden)
        own = listing.add(lambda k, user=user_id: model.recommend(user, k), levels)  # type: ignore[misc]
        if options.fallback == "popularity":
            listing.complete(problem.popular, levels)
        seconds.append(time.perf_counter() - started)
        lists.append([c.content_id for c in listing.chosen])
        added.append(own)

    columns: dict[tuple[str, int], list[float]] = defaultdict(list)
    for (user_id, learner), shown, own in zip(problem.learners.items(), lists, added, strict=True):
        relevant, cold = learner.relevant, learner.relevant & problem.cold_items
        for k in lengths:
            first = shown[:k]
            found = metrics.recall(shown, relevant, k)
            values = {
                "precision": metrics.precision(shown, relevant, k),
                "recall": found,
                "ndcg": metrics.ndcg(shown, relevant, k),
                "cold_item_recall": metrics.recall(shown, cold, k),
                "cold_learner_recall": found if user_id in problem.cold_learners else np.nan,
                "fill_rate": len(first) / k,
                "fallback_rate": float(len(first) > own),
                "diversity": metrics.diversity([problem.catalog.infos[i].tags for i in first]),
                "novelty": float(np.mean([problem.surprise[i] for i in first]))
                if first
                else np.nan,
            }
            for name, value in values.items():
                columns[name, k].append(value)
    return Measured(
        columns={key: np.array(values, dtype=np.float64) for key, values in columns.items()},
        ratings=_rating_errors(problem, model),
        lists=lists,
        own=sum(added),
        costs={
            "fit_s": round(fit_s, 4),
            "latency_p95_ms": round(float(np.percentile(seconds, 95)) * 1000, 3),
            # What the API keeps in memory for it.
            "model_mb": round(sum(a.nbytes for a in model.get_state().values()) / 1024**2, 4),
        },
    )


def _rating_errors(problem: Problem, model: Recommender) -> dict[str, NDArray[np.float64]]:
    """A rating that cannot be predicted is left out, never counted as a guess."""
    columns: dict[str, list[float]] = {name: [] for name in RATINGS}
    for user_id, given in problem.ratings.items():
        guesses = [model.predict_rating(user_id, id_) for id_ in given]
        errors = np.array(
            [
                guess - rating
                for guess, rating in zip(guesses, given.values(), strict=True)
                if guess is not None
            ],
            dtype=np.float64,
        )
        columns["mae"].append(metrics.mae(errors))
        columns["mean_squared"].append(metrics.mean_squared(errors))
        columns["predicted"].append(len(errors) / len(given))
    if not any(columns["predicted"]):
        return {}
    return {name: np.array(values, dtype=np.float64) for name, values in columns.items()}


@dataclass(frozen=True)
class Contender:
    algorithm: str
    config_id: uuid.UUID | None
    measured: Measured


def _groups(problem: Problem, learners: Iterable[str]) -> dict[str, NDArray[np.bool_]]:
    simulated = np.array([problem.simulated[id_] for id_ in learners], dtype=np.bool_)
    return {"all": np.ones_like(simulated), "real": ~simulated, "simulated": simulated}


def summarize(
    problem: Problem, contenders: Sequence[Contender], lengths: Sequence[int], seed: int
) -> list[EvaluationResult]:
    """The first contender is Popularity, to which the others are compared."""
    groups = _groups(problem, problem.learners)
    reference = contenders[0].measured
    rows: list[EvaluationResult] = []
    for group, mask in groups.items():
        if not mask.any():
            continue
        values = {
            (i, name, k): column[mask]
            for i, contender in enumerate(contenders)
            for (name, k), column in contender.measured.columns.items()
        }
        gains = {
            (i, name, k): column - reference.columns[name, k][mask]
            for (i, name, k), column in values.items()
            if i > 0 and name in GAINS
        }
        # Together, so that all are averaged over the same draws of learners.
        estimates = metrics.estimate(
            {("value", *key): column for key, column in values.items()}
            | {("gain", *key): column for key, column in gains.items()},
            seed,
        )
        for i, contender in enumerate(contenders):
            who = {
                "algorithm": contender.algorithm,
                "config_id": contender.config_id,
                "learner_group": group,
            }
            for name, k in contender.measured.columns:
                found = estimates.get(("value", i, name, k))
                if found is None:
                    continue
                gain = estimates.get(("gain", i, name, k))
                rows.append(
                    EvaluationResult(
                        **who,
                        metric=name,
                        k=k,
                        value=found.value,
                        low=found.low,
                        high=found.high,
                        learners=found.learners,
                        gain=gain and gain.value,
                        gain_low=gain and gain.low,
                        gain_high=gain and gain.high,
                    )
                )
            shown = [
                ids for ids, inside in zip(contender.measured.lists, mask, strict=True) if inside
            ]
            for k in lengths:
                # Of the whole catalog, so without an interval: fewer learners always cover less.
                different = {id_ for ids in shown for id_ in ids[:k]}
                share = len(different) / len(problem.catalog.infos)
                rows.append(
                    EvaluationResult(
                        **who, metric="coverage", k=k, value=round(share, 6), learners=len(shown)
                    )
                )
            if group == "all":
                for name, cost in contender.measured.costs.items():
                    rows.append(EvaluationResult(**who, metric=name, value=cost))
    return rows + _rating_rows(problem, contenders, seed)


def _rating_rows(
    problem: Problem, contenders: Sequence[Contender], seed: int
) -> list[EvaluationResult]:
    """MAE, RMSE and the share predicted, for the learners who rated something during the part.

    Each learner counts the same, as in the other metrics.
    """
    rows = []
    for group, mask in _groups(problem, problem.ratings).items():
        if not mask.any():
            continue
        estimates = metrics.estimate(
            {
                (i, name): column[mask]
                for i, contender in enumerate(contenders)
                for name, column in contender.measured.ratings.items()
            },
            seed,
        )
        for (i, name), found in estimates.items():
            metric = name
            if name == "mean_squared":
                metric, found = "rmse", metrics.root(found)
            rows.append(
                EvaluationResult(
                    algorithm=contenders[i].algorithm,
                    config_id=contenders[i].config_id,
                    learner_group=group,
                    metric=metric,
                    value=found.value,
                    low=found.low,
                    high=found.high,
                    learners=found.learners,
                )
            )
    return rows


def execute(db: Session, run_id: uuid.UUID) -> None:
    """Do one queued evaluation. The caller holds `runs.alive(run_id)`."""
    if not runs.claim(db, EvaluationRun, run_id):
        return
    started = time.monotonic()
    try:
        run = find(db, run_id)
        if run is None:
            raise runs.Explained("This evaluation was deleted.")
        lengths, seed = run.k, run.seed
        todo: list[tuple[str, uuid.UUID | None, str, dict[str, Any], dict[str, Any]]] = [
            (reference.label, None, reference.name, {}, {}) for reference in REFERENCES
        ]
        todo += [(_label(c), c.id, c.algorithm, c.params, c.options) for c in run.configs]
        problem = prepare(db, run)
        # Can be long: no transaction stays open meanwhile.
        db.commit()
        contenders = []
        for label, config_id, name, params, options in todo:
            try:
                algorithm = registry.get(name)
                measured = measure(
                    problem,
                    algorithm,
                    algorithm.params_model.model_validate(params),
                    ListOptions.model_validate(options),
                    lengths,
                )
            except Exception as exc:
                raise runs.Explained(f"{label}: {runs.describe(exc)}") from exc
            contenders.append(Contender(name, config_id, measured))
            logger.info("algorithm measured", extra={"run_id": str(run_id), "algorithm": name})
        rows = summarize(problem, contenders, lengths, seed)
        for row in rows:
            row.run_id = run_id
        db.add_all(rows)
        runs.finish(
            db,
            EvaluationRun,
            run_id,
            RunStatus.SUCCEEDED,
            duration_s=round(time.monotonic() - started, 2),
            memory_mb=runs.peak_memory_mb(),
            data=problem.data,
            versions=runs.versions(),
        )
    except Exception as exc:
        db.rollback()
        runs.finish(
            db,
            EvaluationRun,
            run_id,
            RunStatus.FAILED,
            error=runs.describe(exc),
            duration_s=round(time.monotonic() - started, 2),
        )
        # The worker logs it, and counts a failed job.
        raise
