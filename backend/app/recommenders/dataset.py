"""What the algorithms learn from: consenting learners only, and nothing from the cutoff onwards.

Limits of what the database keeps:
- Feedback holds its latest state only. A row changed after the cutoff is left out, as its earlier
  state is unknown.
- Topics of learners, and titles and tags of contents, have no history: they are today's.
"""

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import numpy as np
from numpy.typing import NDArray
from scipy.sparse import csr_array
from sqlalchemy import ColumnElement, Select, and_, case, cast, func, select
from sqlalchemy.dialects.postgresql import DOUBLE_PRECISION, array
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.types import BigInteger, Boolean, Integer, Numeric

from app.config import get_settings
from app.models import Content, Event, EventType, Feedback, Level, Progress, Role, Status, User

# Heartbeats are summed up in `completion`. Searches are personal text, and about no content.
EVENT_TYPES = [t for t in EventType if t not in (EventType.HEARTBEAT, EventType.SEARCH)]
_CODES = {type_.value: code for code, type_ in enumerate(EVENT_TYPES)}
_ON_OFF = {EventType.FAVORITE, EventType.LIKE, EventType.DISLIKE, EventType.NOT_INTERESTED}
_ROWS_AT_ONCE = 50_000


@dataclass(frozen=True)
class Item:
    id: str
    type: str
    title: str
    description: str
    transcript: str
    level: Level
    language: str
    category: str
    tags: tuple[str, ...]
    duration_s: int | None
    published_at: datetime | None


@dataclass(frozen=True)
class Events:
    """One row per event, oldest first. Users and items are positions in the dataset."""

    user: NDArray[np.int32]
    item: NDArray[np.int32]
    type: NDArray[np.int8]  # position in EVENT_TYPES
    value: NDArray[np.float32]  # on or off is 1 or 0; NaN: no value
    at: NDArray[np.int64]  # microseconds since 1970

    def __len__(self) -> int:
        return len(self.user)


@dataclass(frozen=True)
class Dataset:
    """Matrices have one row per learner and one column per item. A missing cell is unknown, not 0.

    Both are ordered by id, so the same data always gives the same dataset.
    """

    cutoff: datetime
    user_ids: list[str]
    interests: list[tuple[str, ...]]
    simulated: NDArray[np.bool_]  # one per learner
    items: list[Item]
    events: Events
    completion: csr_array  # share of unique seconds watched, above 0 and up to 1
    ratings: csr_array  # 1 to 5
    likes: csr_array  # 1: like, -1: dislike
    favorites: csr_array  # 1
    not_interested: csr_array  # 1

    @property
    def item_ids(self) -> list[str]:
        return [item.id for item in self.items]

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.user_ids), len(self.items)

    def counts(self, *types: EventType) -> csr_array:
        """Number of events of these types. Switching something off does not count."""
        events = self.events
        mask = np.isin(events.type, [_CODES[type_] for type_ in types])
        on_off = np.isin(events.type, [_CODES[type_] for type_ in _ON_OFF])
        mask &= ~(on_off & (events.value == 0))
        return _matrix(events.user[mask], events.item[mask], np.ones(mask.sum()), self.shape)

    def summary(self) -> dict[str, str | int]:
        """To keep with each trained model. Results with simulated learners must be labelled."""
        return {
            "cutoff": self.cutoff.isoformat(),
            "learners": len(self.user_ids),
            "simulated_learners": int(self.simulated.sum()),
            "items": len(self.items),
            "events": len(self.events),
            "ratings": int(self.ratings.nnz),
        }


def _matrix(rows: Any, columns: Any, values: Any, shape: tuple[int, int]) -> csr_array:
    """Values for the same cell are added."""
    return csr_array((np.asarray(values, dtype=np.float32), (rows, columns)), shape=shape)


def allowed_learners(include_simulated: bool) -> ColumnElement[bool]:
    """In every query about learners: one who withdraws in the meantime disappears at once."""
    allowed = and_(User.role == Role.LEARNER, User.consent_at.is_not(None))
    return allowed if include_simulated else and_(allowed, User.is_simulated.is_(False))


def _load_events(
    db: Session,
    cutoff: datetime,
    allowed: ColumnElement[bool],
    users: dict[uuid.UUID, int],
    items: dict[uuid.UUID, int],
) -> Events:
    kind = func.jsonb_typeof(Event.value)
    number = case(
        (kind == "number", cast(Event.value, DOUBLE_PRECISION)),
        (kind == "boolean", cast(cast(cast(Event.value, Boolean), Integer), DOUBLE_PRECISION)),
    )
    statement = (
        select(
            Event.user_id,
            Event.content_id,
            Event.type,
            number,
            cast(func.extract("epoch", Event.occurred_at) * 1_000_000, BigInteger),
        )
        .join(User, User.id == Event.user_id)
        .where(allowed, Event.occurred_at < cutoff, Event.type.in_(list(_CODES)))
        .order_by(Event.occurred_at, Event.id)
        # Read in parts: a million rows at once would need gigabytes.
        .execution_options(yield_per=_ROWS_AT_ONCE)
    )
    parts = []
    for rows in db.execute(statement).partitions():
        known = [
            (users[user], items[item], _CODES[type_], np.nan if value is None else value, at)
            for user, item, type_, value, at in rows
            if user in users and item in items
        ]
        parts.append(np.array(known, dtype=_EVENT))
    joined = np.concatenate(parts) if parts else np.empty(0, dtype=_EVENT)
    return Events(**{name: joined[name].copy() for name in _EVENT.names or ()})


_EVENT = np.dtype([("user", "i4"), ("item", "i4"), ("type", "i1"), ("value", "f4"), ("at", "i8")])


def _completion_query(cutoff: datetime, allowed: ColumnElement[bool]) -> Select[Any]:
    """Not progress.completion, which includes what was watched after the cutoff."""
    start, end = (cast(Event.value[i].astext, Numeric) for i in (0, 1))
    merged = (
        select(
            Event.user_id,
            Event.content_id,
            # PostgreSQL merges the intervals, as services/watched.py does.
            func.unnest(func.range_agg(func.numrange(start, end))).label("part"),
        )
        .join(User, User.id == Event.user_id)
        .where(allowed, Event.occurred_at < cutoff, Event.type == EventType.HEARTBEAT.value)
        .group_by(Event.user_id, Event.content_id)
        .subquery()
    )
    seconds = func.least(func.upper(merged.c.part), cast(Progress.duration_s, Numeric))
    return (
        select(
            merged.c.user_id,
            merged.c.content_id,
            cast(
                func.sum(func.greatest(seconds - func.lower(merged.c.part), 0))
                / cast(Progress.duration_s, Numeric),
                DOUBLE_PRECISION,
            ),
        )
        .join(
            Progress,
            and_(Progress.user_id == merged.c.user_id, Progress.content_id == merged.c.content_id),
        )
        .where(Progress.duration_s > 0)
        .group_by(merged.c.user_id, merged.c.content_id, Progress.duration_s)
    )


def _contents(db: Session, cutoff: datetime, allowed: ColumnElement[bool]) -> list[Content]:
    """Published today, and known before the cutoff."""
    contents = db.scalars(
        select(Content)
        .where(Content.status == Status.PUBLISHED)
        .options(selectinload(Content.tags))
        .order_by(Content.id)
    ).all()
    # An item added after the cutoff did not exist yet. Simulated events can be older than their
    # item, though, so one that has events is kept.
    active = set(
        db.scalars(
            select(Event.content_id)
            .join(User, User.id == Event.user_id)
            .where(allowed, Event.occurred_at < cutoff, Event.content_id.is_not(None))
            .distinct()
        )
    )
    return [c for c in contents if c.created_at < cutoff or c.id in active]


def _item(content: Content) -> Item:
    return Item(
        id=str(content.id),
        type=content.type.value,
        title=content.title,
        description=content.description,
        transcript=content.transcript or "",
        level=content.level,
        language=content.language,
        category=content.category_id,
        tags=tuple(sorted(tag.id for tag in content.tags)),
        duration_s=content.duration_s,
        published_at=content.published_at,
    )


def published_items(db: Session) -> list[Item]:
    """The catalog as it is now, for what does not depend on learners."""
    return [
        _item(content)
        for content in db.scalars(
            select(Content)
            .where(Content.status == Status.PUBLISHED)
            .options(selectinload(Content.tags))
            .order_by(Content.id)
        )
    ]


def _simulated(include: bool | None) -> bool:
    return get_settings().environment != "production" if include is None else include


def load(db: Session, cutoff: datetime, *, include_simulated: bool | None = None) -> Dataset:
    """Everything before the cutoff. Simulated learners are included, except in production."""
    allowed = allowed_learners(_simulated(include_simulated))

    learners = db.execute(
        select(User.id, User.interests, User.is_simulated)
        .where(allowed, User.created_at < cutoff)
        .order_by(User.id)
    ).all()
    users = {row.id: position for position, row in enumerate(learners)}
    contents = _contents(db, cutoff, allowed)
    items = {content.id: position for position, content in enumerate(contents)}
    shape = (len(users), len(items))

    def matrix(rows: Iterable[tuple[uuid.UUID, uuid.UUID, float]]) -> csr_array:
        known = [(users[u], items[c], v) for u, c, v in rows if u in users and c in items]
        return _matrix([k[0] for k in known], [k[1] for k in known], [k[2] for k in known], shape)

    opinions = db.execute(
        select(
            Feedback.user_id,
            Feedback.content_id,
            Feedback.rating,
            Feedback.like,
            Feedback.favorite,
            Feedback.not_interested,
        )
        .join(User, User.id == Feedback.user_id)
        .where(allowed, Feedback.updated_at < cutoff)
    ).all()
    watched = db.execute(_completion_query(cutoff, allowed))
    return Dataset(
        cutoff=cutoff,
        user_ids=[str(id_) for id_ in users],
        interests=[tuple(row.interests) for row in learners],
        simulated=np.array([row.is_simulated for row in learners], dtype=np.bool_),
        items=[_item(content) for content in contents],
        events=_load_events(db, cutoff, allowed, users, items),
        completion=matrix((user, content, share) for user, content, share in watched),
        ratings=matrix((o.user_id, o.content_id, o.rating) for o in opinions if o.rating),
        likes=matrix(
            (o.user_id, o.content_id, 1 if o.like else -1) for o in opinions if o.like is not None
        ),
        favorites=matrix((o.user_id, o.content_id, 1) for o in opinions if o.favorite),
        not_interested=matrix((o.user_id, o.content_id, 1) for o in opinions if o.not_interested),
    )


# For the offline evaluation only: what happened later. Never given to an algorithm.


@dataclass(frozen=True)
class Outcome:
    user_id: str
    content_id: str
    kind: str  # complete, favorite, rating or not_interested
    value: float
    at: datetime


@dataclass(frozen=True)
class Period:
    """What was known at its start, and every outcome up to its end, oldest first."""

    start: datetime
    end: datetime
    items: list[Item]
    simulated: dict[str, bool]  # for each learner who joined before the end
    outcomes: list[Outcome]


def boundaries(
    db: Session,
    cutoff: datetime,
    shares: Sequence[float],
    types: Iterable[EventType],
    *,
    include_simulated: bool | None = None,
) -> list[datetime]:
    """The moments when these shares of the activity had happened. Empty without any activity."""
    moments = db.scalar(
        select(func.percentile_disc(array(list(shares))).within_group(Event.occurred_at))
        .join(User, User.id == Event.user_id)
        .where(
            allowed_learners(_simulated(include_simulated)),
            Event.occurred_at < cutoff,
            Event.type.in_([type_.value for type_ in types]),
        )
    )
    return list(moments or [])


def load_period(
    db: Session, start: datetime, end: datetime, *, include_simulated: bool | None = None
) -> Period:
    allowed = allowed_learners(_simulated(include_simulated))
    learners = db.execute(
        select(User.id, User.is_simulated).where(allowed, User.created_at < end).order_by(User.id)
    )
    outcomes = [
        Outcome(str(user), str(content), type_, 0.0 if value is False else 1.0, at)
        for user, content, type_, value, at in db.execute(
            select(Event.user_id, Event.content_id, Event.type, Event.value, Event.occurred_at)
            .join(User, User.id == Event.user_id)
            .where(
                allowed,
                Event.occurred_at < end,
                Event.type.in_([EventType.COMPLETE.value, EventType.FAVORITE.value]),
            )
            .order_by(Event.occurred_at, Event.id)
        )
    ]
    opinions = db.execute(
        select(
            Feedback.user_id,
            Feedback.content_id,
            Feedback.rating,
            Feedback.not_interested,
            Feedback.updated_at,
        )
        .join(User, User.id == Feedback.user_id)
        .where(allowed, Feedback.updated_at < end)
        .order_by(Feedback.updated_at, Feedback.user_id, Feedback.content_id)
    )
    for user, content, rating, refused, at in opinions:
        if rating is not None:
            outcomes.append(Outcome(str(user), str(content), "rating", rating, at))
        if refused:
            outcomes.append(Outcome(str(user), str(content), "not_interested", 1.0, at))
    return Period(
        start=start,
        end=end,
        items=[_item(content) for content in _contents(db, start, allowed)],
        simulated={str(row.id): row.is_simulated for row in learners},
        outcomes=outcomes,
    )
