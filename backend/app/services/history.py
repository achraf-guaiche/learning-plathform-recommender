"""Everything stored about what a learner did. Every query is limited to that learner.

A new table about learners' activity must be added here, so that they can see and delete it.
"""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import delete, func, select, union_all
from sqlalchemy.orm import Session

from app.models import Content, Feedback, Progress
from app.services import feedback, progress

TABLES = (Progress, Feedback)


@dataclass(frozen=True)
class Entry:
    content: Content
    last_activity_at: datetime
    progress: Progress | None
    feedback: Feedback | None


def list_entries(
    db: Session, user_id: uuid.UUID, page: int, page_size: int
) -> tuple[list[Entry], int]:
    """One entry per content, latest activity first, and the total number."""
    activity = union_all(
        *(
            select(table.content_id, table.updated_at).where(table.user_id == user_id)
            for table in TABLES
        )
    ).subquery()
    last = func.max(activity.c.updated_at).label("last")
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
    entries = [
        Entry(content, last_at, stopped.get(content.id), opinions.get(content.id))
        for content, last_at in rows
    ]
    return entries, total


def forget(db: Session, user_id: uuid.UUID, content_id: uuid.UUID | None = None) -> None:
    """Delete the history about one content, or all of it."""
    for table in TABLES:
        statement = delete(table).where(table.user_id == user_id)
        if content_id is not None:
            statement = statement.where(table.content_id == content_id)
        db.execute(statement)
    db.commit()
