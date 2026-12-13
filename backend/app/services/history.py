"""Everything stored about what a learner did. Every query is limited to that learner.

A new table about learners' activity must be added here, so that they can see and delete it.
The lists they were given (RecommendationLog) are not one content each: they are deleted only.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, or_, select, union_all
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.models import Content, Event, EventType, Feedback, Progress, RecommendationLog
from app.services import feedback, progress

# Each table with its time column.
TABLES: dict[type[Progress] | type[Feedback] | type[Event], InstrumentedAttribute[datetime]] = {
    Progress: Progress.updated_at,
    Feedback: Feedback.updated_at,
    Event: Event.occurred_at,
}


@dataclass(frozen=True)
class Entry:
    content: Content
    last_activity_at: datetime
    progress: Progress | None
    feedback: Feedback | None
    events: int
    pages_read: int


def list_entries(
    db: Session, user_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[Entry], int]:
    """One entry per content, latest activity first, and the total number."""
    activity = union_all(
        *(
            select(table.content_id, time.label("at")).where(
                table.user_id == user_id,
                table.content_id.is_not(None),
                # Only shown among suggestions: the learner did nothing with it.
                *([Event.type != EventType.IMPRESSION] if table is Event else []),
            )
            for table, time in TABLES.items()
        )
    ).subquery()
    last = func.max(activity.c.at).label("last")
    grouped = select(activity.c.content_id, last).group_by(activity.c.content_id).subquery()
    total = db.scalar(select(func.count()).select_from(grouped)) or 0
    rows = db.execute(
        select(Content, grouped.c.last)
        .join(grouped, grouped.c.content_id == Content.id)
        .order_by(grouped.c.last.desc(), Content.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    ).all()
    ids = [content.id for content, _ in rows]
    stopped = progress.of_user(db, user_id, ids)
    opinions = feedback.of_user(db, user_id, ids)
    counted = db.execute(
        select(
            Event.content_id,
            func.count(),
            func.count(Event.value.distinct()).filter(Event.type == EventType.PDF_VIEW),
        )
        .where(
            Event.user_id == user_id,
            Event.content_id.in_(ids),
            Event.type != EventType.IMPRESSION,
        )
        .group_by(Event.content_id)
    )
    counts = {content_id: (events, pages) for content_id, events, pages in counted}
    entries = [
        Entry(
            content,
            last_at,
            stopped.get(content.id),
            opinions.get(content.id),
            *counts.get(content.id, (0, 0)),
        )
        for content, last_at in rows
    ]
    return entries, total


def count_lists(db: Session, user_id: uuid.UUID) -> int:
    """Lists of suggestions made for this learner."""
    mine = select(func.count()).select_from(RecommendationLog)
    return db.scalar(mine.where(RecommendationLog.user_id == user_id)) or 0


def list_searches(
    db: Session, user_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[Event], int]:
    """Latest first, and the total number."""
    mine = select(Event).where(Event.user_id == user_id, Event.type == EventType.SEARCH)
    total = db.scalar(select(func.count()).select_from(mine.subquery())) or 0
    ordered = mine.order_by(Event.occurred_at.desc(), Event.id)
    return list(db.scalars(ordered.limit(page_size).offset((page - 1) * page_size))), total


def forget_searches(db: Session, user_id: uuid.UUID) -> None:
    db.execute(delete(Event).where(Event.user_id == user_id, Event.type == EventType.SEARCH))
    db.commit()


def forget(db: Session, user_id: uuid.UUID, content_id: uuid.UUID | None = None) -> None:
    """Delete the history about one content, or all of it."""
    for table in TABLES:
        statement = delete(table).where(table.user_id == user_id)
        if content_id is not None:
            statement = statement.where(table.content_id == content_id)
        db.execute(statement)
    lists = delete(RecommendationLog).where(RecommendationLog.user_id == user_id)
    if content_id is not None:
        # Suggested beside others, or looked at: the whole list goes.
        lists = lists.where(
            or_(
                RecommendationLog.similar_to == content_id,
                RecommendationLog.items.contains([str(content_id)]),
            )
        )
    db.execute(lists)
    db.commit()
