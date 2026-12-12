"""Simulated learners, so that algorithms have something to learn from before real activity exists.

Everything comes from the seed: the same seed, end and catalog give the same rows. The numbers
below were chosen to look plausible. They were not measured on real learners, so results on this
data show that an algorithm works, never how good it would be for real people.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

import numpy as np
from sqlalchemy import delete, func, insert, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.dialects.postgresql.ranges import MultiRange
from sqlalchemy.orm import Session, selectinload

from app.models import (
    Content,
    ContentType,
    Event,
    EventType,
    Feedback,
    Level,
    Progress,
    Status,
    Tag,
    User,
)
from app.services.progress import FINISHED_AT
from app.services.watched import COMPLETE_AT, completion

HEARTBEAT_S = 10
# The database does not know the length of a PDF.
PDF_PAGES = 2
# How much more often a learner picks an item about a favorite topic.
TOPIC_WEIGHT = 6.0
SEEN_WEIGHT = 0.2
# For half of the learners. Low on purpose: with a small catalog, more visits would leave nothing
# to recommend.
VISITS_PER_WEEK = 0.7
# By level of the item minus level of the learner.
LEVEL_WEIGHT = {-2: 0.2, -1: 0.5, 0: 1.0, 1: 0.7, 2: 0.2}
LEVELS = list(Level)
# Learners inserted at a time, to keep the memory small.
CHUNK = 100
# Any number, the same for every run: two runs must not mix.
LOCK = 18_018


class NoContent(Exception):
    """There is no published item to watch or read."""


@dataclass(frozen=True)
class Item:
    id: uuid.UUID
    duration_s: int | None  # None for a PDF
    tags: frozenset[str]
    level: int
    popularity: float


@dataclass(frozen=True)
class Summary:
    learners: int
    events: int


@dataclass
class _Seen:
    """What a learner did with one item so far."""

    satisfaction: float
    position: float = 0
    finished: bool = False
    intervals: list[Range[Decimal]] = field(default_factory=list)
    share: float = 0
    completed: bool = False
    rated: bool = False
    refused: bool = False
    last_at: datetime | None = None


def merge(intervals: Sequence[Range[Decimal]], new: Range[Decimal]) -> list[Range[Decimal]]:
    """The same sum as PostgreSQL's multirange, which services/watched.py uses."""
    merged: list[tuple[Decimal, Decimal]] = []
    for part in sorted([*intervals, new], key=lambda r: r.lower or Decimal(0)):
        start, end = part.lower or Decimal(0), part.upper or Decimal(0)
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return [Range(start, end) for start, end in merged]


class _Learner:
    def __init__(
        self,
        seed: int,
        number: int,
        items: Sequence[Item],
        topics: Sequence[tuple[str, str]],
        start: datetime,
        end: datetime,
    ) -> None:
        # A stream for each learner: the others do not change when more are added.
        self.rng = rng = np.random.default_rng([seed, number])
        self.items = items
        self.end = end
        self.id = self._uuid()
        count = min(int(rng.integers(1, 4)), len(topics))
        chosen = rng.choice(len(topics), size=count, replace=False)
        self.topics = [topics[int(i)] for i in chosen]
        self.level = int(rng.choice(3, p=[0.5, 0.35, 0.15]))
        self.patience = float(rng.uniform(0.6, 1.2))
        self.seen: dict[int, _Seen] = {}
        self.events: list[dict[str, Any]] = []
        self.feedback: list[dict[str, Any]] = []

        ids = {topic for topic, _ in self.topics}
        self.matches = [bool(ids & item.tags) for item in items]
        self.weights = np.array(
            [
                item.popularity
                * (TOPIC_WEIGHT if match else 1.0)
                * LEVEL_WEIGHT[item.level - self.level]
                for item, match in zip(items, self.matches, strict=True)
            ]
        )

        # New learners keep arriving, except at the very end.
        days = (end - start).days
        joined = int(rng.integers(0, max(1, int(days * 0.8))))
        per_week = float(np.clip(rng.lognormal(np.log(VISITS_PER_WEEK), 0.7), 0.1, 7))
        visits = int(rng.poisson(per_week * (days - joined) / 7))
        visit_days = sorted([joined, *(int(d) for d in rng.integers(joined, days, size=visits))])
        self.now = start
        self.created_at: datetime | None = None
        for day in visit_days:
            at = start + timedelta(days=day, hours=float(rng.triangular(7, 18, 22)))
            # A second visit on the same day starts after the first one.
            self.now = max(at, self.now + timedelta(hours=1))
            if self.created_at is None:
                self.created_at = self.now - timedelta(minutes=2)
            self._visit()

    def _uuid(self) -> uuid.UUID:
        return uuid.UUID(bytes=self.rng.bytes(16), version=4)

    def _wait(self, low: float, high: float) -> None:
        self.now += timedelta(milliseconds=int(self.rng.uniform(low, high) * 1000))

    def _chance(self, probability: float) -> bool:
        return bool(self.rng.random() < probability)

    def _event(self, type_: EventType, item: Item | None, value: Any = None) -> None:
        self.events.append(
            {
                "id": self._uuid(),
                "user_id": self.id,
                "content_id": item.id if item else None,
                "type": type_.value,
                "value": value,
                "session_id": self.visit_id,
                "occurred_at": self.now,
                "received_at": self.now,
            }
        )

    def _visit(self) -> None:
        self.visit_id = self._uuid()
        opened: set[int] = set()
        for _ in range(1 + min(int(self.rng.poisson(0.8 * self.patience)), 5)):
            index = self._choose(opened)
            if index is None:
                return
            item = self.items[index]
            # Nothing may happen after the end: 10 minutes cover everything but the video.
            if self.now + timedelta(seconds=(item.duration_s or 0) + 600) > self.end:
                return
            if not opened and self._chance(0.2):
                label = self.topics[int(self.rng.integers(len(self.topics)))][1]
                self._event(EventType.SEARCH, None, label.lower())
                self._wait(3, 20)
            opened.add(index)
            self._view(index, item)
            self._wait(5, 60)

    def _choose(self, opened: set[int]) -> int | None:
        weights = self.weights.copy()
        for index, seen in self.seen.items():
            weights[index] *= 0 if seen.refused else SEEN_WEIGHT
        weights[list(opened)] = 0
        total = weights.sum()
        return int(self.rng.choice(len(weights), p=weights / total)) if total > 0 else None

    def _view(self, index: int, item: Item) -> None:
        if index not in self.seen:
            liking = 0.8 if self.matches[index] else 0.45
            liking -= 0.1 * abs(item.level - self.level)
            self.seen[index] = _Seen(float(np.clip(self.rng.normal(liking, 0.18), 0, 1)))
        seen = self.seen[index]
        self._event(EventType.OPEN, item)
        self._wait(1, 15)
        share = float(self.rng.normal(0.15 + seen.satisfaction, 0.2)) * self.patience
        share = float(np.clip(share, 0.05, 1))
        if item.duration_s is None:
            self._read(item, share)
        else:
            self._watch(item, item.duration_s, seen, share)
        seen.last_at = self.now
        if not seen.rated:
            self._give_opinion(item, seen)

    def _read(self, item: Item, share: float) -> None:
        for page in range(1, max(1, round(share * PDF_PAGES)) + 1):
            # Less than 5 seconds would not count as read.
            self._wait(5, 90)
            self._event(EventType.PDF_VIEW, item, page)

    def _watch(self, item: Item, duration: int, seen: _Seen, share: float) -> None:
        # Where they stopped, or from the beginning when it was finished.
        position = 0.0 if seen.finished else seen.position
        stop = round(max(share * duration, min(position + 3, duration)), 1)
        self._event(EventType.PLAY, item, position)
        if self._chance(0.15) and stop - position > 6:
            # Impatient: jumps over a part, which is then not watched.
            middle = round((position + stop) / 2, 1)
            self._play(item, duration, seen, position, round(middle - 2, 1))
            position = middle
            self._event(EventType.SEEK, item, position)
        self._play(item, duration, seen, position, stop)
        self._event(EventType.PAUSE, item, stop)
        seen.position = stop
        seen.finished = seen.finished or stop >= FINISHED_AT * duration

    def _play(self, item: Item, duration: int, seen: _Seen, start: float, stop: float) -> None:
        while start < stop:
            end = round(min(start + HEARTBEAT_S, stop), 1)
            self.now += timedelta(seconds=end - start)
            self._event(EventType.HEARTBEAT, item, [start, end])
            seen.intervals = merge(seen.intervals, Range(Decimal(str(start)), Decimal(str(end))))
            seen.share = completion(seen.intervals, duration)
            if seen.share >= COMPLETE_AT and not seen.completed:
                seen.completed = True
                self._event(EventType.COMPLETE, item, round(seen.share, 3))
            start = end

    def _give_opinion(self, item: Item, seen: _Seen) -> None:
        """Most people say nothing."""
        opinion: dict[str, Any] = {}
        liked = seen.satisfaction
        if self._chance(0.25):
            rating = round(1 + 4 * liked + float(self.rng.normal(0, 0.4)))
            opinion["rating"] = min(max(rating, 1), 5)
        if self._chance(0.3) and not 0.4 < liked < 0.6:
            opinion["like"] = liked >= 0.6
        if liked > 0.75 and self._chance(0.3):
            opinion["favorite"] = True
        if liked < 0.3 and self._chance(0.3):
            opinion["not_interested"] = True
        if not opinion:
            return
        seen.rated = True
        seen.refused = "not_interested" in opinion
        for name in ("favorite", "like", "not_interested"):
            if name in opinion:
                self._wait(1, 5)
                type_ = EventType.DISLIKE if opinion[name] is False else EventType(name)
                self._event(type_, item, True)
        self.feedback.append(
            {
                "user_id": self.id,
                "content_id": item.id,
                "favorite": False,
                "like": None,
                "rating": None,
                "not_interested": False,
                "updated_at": self.now,
                **opinion,
            }
        )

    def user(self, email: str) -> dict[str, Any]:
        return {
            "id": self.id,
            "email": email,
            "password_hash": "!",
            "is_simulated": True,
            "interests": [topic for topic, _ in self.topics],
            "created_at": self.created_at,
            "updated_at": self.created_at,
            "onboarded_at": self.created_at,
            # They agree to everything, so that training includes them.
            "consent_at": self.created_at,
            "consent_answered_at": self.created_at,
        }

    def progress(self) -> list[dict[str, Any]]:
        return [
            {
                "user_id": self.id,
                "content_id": self.items[index].id,
                "last_position_s": int(seen.position),
                "finished": seen.finished,
                "watched_intervals": MultiRange(seen.intervals),
                "duration_s": self.items[index].duration_s,
                "completion": seen.share,
                "updated_at": seen.last_at,
            }
            for index, seen in self.seen.items()
            if self.items[index].duration_s is not None
        ]


def _published_items(db: Session, seed: int) -> list[Item]:
    contents = db.scalars(
        select(Content)
        .where(Content.status == Status.PUBLISHED)
        .options(selectinload(Content.tags))
        # By title first: ids are different in each database.
        .order_by(Content.title, Content.id)
    )
    # Learners are numbered from 1.
    rng = np.random.default_rng([seed, 0])
    return [
        Item(
            id=content.id,
            duration_s=content.duration_s if content.type == ContentType.VIDEO else None,
            tags=frozenset(tag.id for tag in content.tags),
            level=LEVELS.index(content.level),
            popularity=float(rng.lognormal(0, 0.8)),
        )
        for content in contents
        # The length of a video is needed to know which share was watched.
        if content.type == ContentType.PDF or content.duration_s
    ]


def _delete(db: Session) -> int:
    removed = db.scalars(delete(User).where(User.is_simulated).returning(User.id))
    return len(removed.all())


def remove(db: Session) -> int:
    """Delete every simulated learner. Their events, progress and feedback go with them."""
    removed = _delete(db)
    db.commit()
    return removed


def generate(db: Session, *, learners: int, days: int, seed: int, end: datetime) -> Summary:
    """Replace all simulated learners, in one transaction: a failure leaves the previous ones."""
    db.execute(select(func.pg_advisory_xact_lock(LOCK)))
    items = _published_items(db, seed)
    # Only topics that something is about.
    used = frozenset[str]().union(*(item.tags for item in items))
    topics = [(t.id, t.label) for t in db.scalars(select(Tag).order_by(Tag.id)) if t.id in used]
    if not topics:
        db.rollback()
        raise NoContent
    _delete(db)
    start = end - timedelta(days=days)
    total = 0
    for first in range(1, learners + 1, CHUNK):
        numbers = range(first, min(first + CHUNK, learners + 1))
        group = [_Learner(seed, number, items, topics, start, end) for number in numbers]
        rows: list[tuple[type[User | Event | Progress | Feedback], list[dict[str, Any]]]] = [
            (
                User,
                [
                    learner.user(f"learner-{number}@simulated.invalid")
                    for number, learner in zip(numbers, group, strict=True)
                ],
            ),
            (Event, [row for learner in group for row in learner.events]),
            (Progress, [row for learner in group for row in learner.progress()]),
            (Feedback, [row for learner in group for row in learner.feedback]),
        ]
        for table, values in rows:
            if values:
                db.execute(insert(table), values)
        total += sum(len(learner.events) for learner in group)
    db.commit()
    return Summary(learners=learners, events=total)
