"""Where a learner stopped. Every query is limited to that learner."""

import uuid
from collections.abc import Sequence

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Progress

FINISHED_AT = 0.95  # of the duration


def save(
    db: Session, user_id: uuid.UUID, content_id: uuid.UUID, position_s: float, duration_s: float
) -> Progress:
    """One row per learner and content, even when two saves arrive together."""
    new = insert(Progress).values(
        user_id=user_id,
        content_id=content_id,
        last_position_s=int(position_s),
        finished=position_s >= FINISHED_AT * duration_s,
    )
    statement = new.on_conflict_do_update(
        index_elements=[Progress.user_id, Progress.content_id],
        set_={
            "last_position_s": new.excluded.last_position_s,
            "finished": or_(Progress.finished, new.excluded.finished),
            "updated_at": func.now(),
        },
    ).returning(Progress)
    saved = db.scalars(statement, execution_options={"populate_existing": True}).one()
    db.commit()
    return saved


def of_user(
    db: Session, user_id: uuid.UUID, content_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Progress]:
    rows = db.scalars(
        select(Progress).where(Progress.user_id == user_id, Progress.content_id.in_(content_ids))
    )
    return {row.content_id: row for row in rows}
