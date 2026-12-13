"""The list each learner gets: the published model, the shared options, then the fallback.

Never shown: what is not published, not interested in, or finished.
Without consent, the order comes from the topics chosen and from what others like, and nothing is
recorded.
"""

import logging
import threading
import time
import uuid
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, field

from sqlalchemy import ARRAY, Text, Uuid, and_, any_, cast, func, or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import (
    Content,
    Event,
    Feedback,
    Level,
    Progress,
    RecommendationLog,
    Role,
    Status,
    Tag,
    User,
    content_tags,
)
from app.recommenders.algorithms.popularity import INTEREST, UniqueLearners
from app.recommenders.base import Scored
from app.recommenders.dataset import allowed_learners
from app.recommenders.options import WINDOW, Candidate, ListOptions, pick, similarity
from app.services import serving
from app.services.watched import COMPLETE_AT

logger = logging.getLogger(__name__)

LEVELS = list(Level)
TOPICS = "topics"
SHARED_TAGS = "shared_tags"
POPULARITY_TTL_S = 600


@dataclass(frozen=True)
class Item:
    content_id: str
    score: float
    reason: str


@dataclass(frozen=True)
class Found:
    recommendation_id: uuid.UUID | None
    algorithm: str
    version: int | None
    items: list[Item]


class Popularity:
    """How many learners were interested in each published content, most first.

    The same measure as the algorithm `unique_learners`, read from the database: it still answers
    when there is no model or no storage. A content nobody opened has 0, and the newest comes first.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._value: list[Scored] | None = None
        self._read_at = 0.0

    def clear(self) -> None:
        self._value = None

    def _fresh(self) -> bool:
        return self._value is not None and time.monotonic() - self._read_at < POPULARITY_TTL_S

    def get(self, db: Session) -> list[Scored]:
        # One request reads it again; the others use the previous one, if there is one.
        if not self._fresh() and self._lock.acquire(blocking=self._value is None):
            try:
                if not self._fresh():
                    self._value = self._read(db)
                    self._read_at = time.monotonic()
            finally:
                self._lock.release()
        return self._value or []

    def _read(self, db: Session) -> list[Scored]:
        simulated = get_settings().environment != "production"
        pairs = (
            select(Event.content_id, Event.user_id)
            .join(User, User.id == Event.user_id)
            .where(
                allowed_learners(simulated),
                Event.type.in_([type_.value for type_ in INTEREST]),
                # Switching a favorite off is not a sign of interest.
                cast(Event.value, Text).is_distinct_from("false"),
            )
            .distinct()
            .subquery()
        )
        learners = func.count(pairs.c.user_id)
        rows = db.execute(
            select(Content.id, learners)
            .outerjoin(pairs, pairs.c.content_id == Content.id)
            .where(Content.status == Status.PUBLISHED)
            .group_by(Content.id)
            .order_by(learners.desc(), Content.published_at.desc(), Content.id)
        )
        return [Scored(str(id_), float(count)) for id_, count in rows]


popularity = Popularity()


@dataclass(frozen=True)
class _Info:
    category: str
    level: int
    tags: frozenset[str]


@dataclass
class _Listing:
    """One list being made."""

    db: Session
    n: int
    options: ListOptions
    excluded: Collection[str]
    chosen: list[Candidate] = field(default_factory=list)
    _known: dict[str, _Info | None] = field(default_factory=dict)
    _bounded: bool = False

    def _describe(self, ids: Sequence[str]) -> None:
        """Read what is published, now: a model can be older than the last change."""
        if not (new := [id_ for id_ in ids if id_ not in self._known]):
            return
        self._known.update(dict.fromkeys(new))
        rows = self.db.execute(
            select(Content.id, Content.category_id, Content.level)
            .add_columns(func.array_agg(content_tags.c.tag_id))
            .outerjoin(content_tags, content_tags.c.content_id == Content.id)
            .where(
                # One array: thousands of separate values are slow to send.
                Content.id == any_(cast([uuid.UUID(id_) for id_ in new], ARRAY(Uuid))),
                Content.status == Status.PUBLISHED,
            )
            .group_by(Content.id)
        )
        for id_, category, level, tags in rows:
            known = frozenset(tag for tag in tags if tag is not None)
            self._known[str(id_)] = _Info(category, LEVELS.index(level), known)

    def add(self, ranked: Callable[[int], list[Scored]], levels: range | None) -> int:
        """Complete the list from a ranking, asked for its first k contents. Returns how many."""
        before = len(self.chosen)
        asked = WINDOW + len(self.excluded) + before
        while len(self.chosen) < self.n:
            ranking = ranked(asked)
            left = [s for s in ranking if s.content_id not in self.excluded]
            self._describe([s.content_id for s in left])
            pool = [
                Candidate(s.content_id, s.score, info.category, info.tags)
                for s in left
                if (info := self._known[s.content_id]) is not None
                and (levels is None or info.level in levels)
            ]
            chosen = pick(pool, self.chosen[:before], self.n, self.options)
            if len(chosen) >= self.n or len(ranking) < asked:
                self.chosen = chosen
                break
            if not self._bounded:
                # No need to read the whole catalog for more than the category limit allows.
                self._bounded = True
                categories = select(func.count(Content.category_id.distinct()))
                count = self.db.scalar(categories.where(Content.status == Status.PUBLISHED)) or 0
                self.n = min(self.n, count * self.options.max_per_category)
                continue
            asked *= 4
        return len(self.chosen) - before


def _history(db: Session, user_id: uuid.UUID) -> tuple[set[str], set[str], int | None]:
    """Contents refused, contents finished, and the highest level finished."""
    refused = db.scalars(
        select(Feedback.content_id).where(Feedback.user_id == user_id, Feedback.not_interested)
    )
    finished = db.execute(
        select(Progress.content_id, Content.level)
        .join(Content, Content.id == Progress.content_id)
        .where(
            Progress.user_id == user_id,
            or_(Progress.finished, Progress.completion >= COMPLETE_AT),
        )
    ).all()
    levels = [LEVELS.index(level) for _, level in finished]
    done = {str(id_) for id_, _ in finished}
    return {str(id_) for id_ in refused}, done, max(levels, default=None)


def _record(
    db: Session, user: User, items: Sequence[Item], started: float, **values: object
) -> uuid.UUID:
    log = RecommendationLog(
        user_id=user.id,
        items=[item.content_id for item in items],
        scores=[item.score for item in items],
        latency_ms=round((time.perf_counter() - started) * 1000, 1),
        **values,
    )
    db.add(log)
    db.commit()
    return log.id


def _tracked(user: User) -> bool:
    return user.consent_at is not None and user.role == Role.LEARNER


def _popular_reason(score: float) -> str:
    return "Popular with learners" if score > 0 else "Recently added"


def for_user(db: Session, user: User, limit: int | None = None) -> Found:
    started = time.perf_counter()
    published = serving.live(db)
    options = published.options if published else ListOptions()
    refused, finished, level = _history(db, user.id)
    listing = _Listing(
        db,
        limit or options.top_n,
        options,
        refused | finished if options.exclude_completed else refused,
    )
    if not _tracked(user):
        return _from_topics(db, user, listing)

    levels = None
    if options.level_filter == "same_or_next" and level is not None:
        levels = range(level, level + 2)
    run_id, problem = None, None
    reasons: dict[str, str] = {}
    try:
        if published is None:
            raise serving.NoModel("not_published")
        loaded = serving.models.get(published)
        model = loaded.model
        listing.add(lambda k: model.recommend(str(user.id), k), levels)
        reasons = {c.content_id: model.explain(str(user.id), c.content_id) for c in listing.chosen}
        run_id = loaded.run_id
    except serving.NoModel as exc:
        problem = exc.reason
    except Exception as exc:  # a mistake in an algorithm must not leave the learner without a list
        logger.exception("algorithm failed", extra={"error": type(exc).__name__})
        db.rollback()
        problem = "algorithm_failed"
        listing.chosen, reasons = [], {}
    from_model = len(listing.chosen)
    if options.fallback == "popularity" or problem is not None:
        popular = popularity.get(db)
        listing.add(lambda k: popular[:k], levels)
        if levels is not None and levels.start > 0:
            # Never harder; easier is better than nothing.
            listing.add(lambda k: popular[:k], range(levels.start))
    items = [
        Item(c.content_id, c.score, reasons.get(c.content_id) or _popular_reason(c.score))
        for c in listing.chosen
    ]
    added = len(items) - from_model
    # An empty list from a working model is still the answer of that model.
    source = "model" if run_id and not added else "mixed" if from_model else "popularity"
    log_id = _record(
        db,
        user,
        items,
        started,
        model_run_id=run_id,
        source=source,
        fallback_items=added,
        problem=problem,
    )
    if source == "popularity" or published is None:
        return Found(log_id, UniqueLearners.name, None, items)
    return Found(log_id, published.algorithm, published.version, items)


def _from_topics(db: Session, user: User, listing: _Listing) -> Found:
    """Popular contents of the topics chosen, then the others. Nothing is recorded."""
    popular = popularity.get(db)
    tagged = select(content_tags.c.content_id).where(content_tags.c.tag_id.in_(user.interests))
    mine = {str(id_) for id_ in db.scalars(tagged.distinct())}
    in_topics = [s for s in popular if s.content_id in mine]
    count = listing.add(lambda k: in_topics[:k], None)
    listing.add(lambda k: popular[:k], None)
    items = [
        Item(
            c.content_id,
            c.score,
            _popular_reason(c.score)
            if position >= count
            else "Popular in your topics"
            if c.score > 0
            else "New in your topics",
        )
        for position, c in enumerate(listing.chosen)
    ]
    return Found(None, TOPICS if count else UniqueLearners.name, None, items)


def similar_to(db: Session, user: User, content: Content, limit: int | None = None) -> Found:
    """By share of common tags, until content-based algorithms exist (FEAT-026)."""
    started = time.perf_counter()
    refused, finished, _ = _history(db, user.id)
    labels = {tag.id: tag.label for tag in content.tags}
    sharing = select(content_tags.c.content_id).where(content_tags.c.tag_id.in_(labels))
    rows = db.execute(
        select(Content.id, Content.category_id, func.array_agg(Tag.id))
        .join(content_tags, content_tags.c.content_id == Content.id)
        .join(Tag, Tag.id == content_tags.c.tag_id)
        .where(
            and_(Content.id.in_(sharing), Content.id != content.id),
            Content.status == Status.PUBLISHED,
        )
        .group_by(Content.id)
    ).all()
    hidden = refused | finished
    own = frozenset(labels)
    ranked = sorted(
        (
            # Among equals, the same category first.
            (-similarity(own, frozenset(tags)), category != content.category_id, str(id_), tags)
            for id_, category, tags in rows
            if str(id_) not in hidden
        ),
        key=lambda row: row[:3],
    )
    items = [
        Item(
            id_,
            -negative,
            "Also about " + " and ".join(sorted(labels[tag] for tag in tags if tag in labels)[:2]),
        )
        for negative, _, id_, tags in ranked[: limit or ListOptions().top_n]
    ]
    log_id = None
    if _tracked(user):
        log_id = _record(db, user, items, started, source="similar", similar_to=content.id)
    return Found(log_id, SHARED_TAGS, None, items)
