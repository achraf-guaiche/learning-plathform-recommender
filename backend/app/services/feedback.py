"""What a learner thinks of contents. Every query is limited to that learner."""

import uuid
from collections.abc import Mapping, Sequence

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Feedback


def save(
    db: Session,
    user_id: uuid.UUID,
    content_id: uuid.UUID,
    changes: Mapping[str, bool | int | None],
) -> Feedback:
    """Changes only these fields, even when two saves arrive together."""
    statement = (
        insert(Feedback)
        .values(user_id=user_id, content_id=content_id, **changes)
        .on_conflict_do_update(
            index_elements=[Feedback.user_id, Feedback.content_id],
            set_={**changes, "updated_at": func.now()},
        )
        .returning(Feedback)
    )
    saved = db.scalars(statement, execution_options={"populate_existing": True}).one()
    db.commit()
    return saved


def of_user(
    db: Session, user_id: uuid.UUID, content_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, Feedback]:
    rows = db.scalars(
        select(Feedback).where(Feedback.user_id == user_id, Feedback.content_id.in_(content_ids))
    )
    return {row.content_id: row for row in rows}
