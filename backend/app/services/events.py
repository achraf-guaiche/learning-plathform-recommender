"""Recording what learners do, with their consent only."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Content, ContentType, Event, Status, User
from app.schemas.events import (
    BatchResult,
    EventInput,
    HeartbeatEvent,
    PdfViewEvent,
    PlayerEvent,
    Reason,
    RefusedEvent,
    event_adapter,
)
from app.services import watched

MAX_AGE = timedelta(hours=24)
# Left after correcting the clock: the time that the request took.
TOLERANCE = timedelta(minutes=1)


class NoConsent(Exception):
    pass


def _check_consent(db: Session, user_id: uuid.UUID) -> None:
    """The row stays locked until the events are stored, so withdrawing applies at once."""
    allowed_at = db.scalar(
        select(User.consent_at).where(User.id == user_id).with_for_update(read=True)
    )
    if allowed_at is None:
        db.rollback()
        raise NoConsent


def _published(db: Session, ids: set[uuid.UUID]) -> dict[uuid.UUID, ContentType]:
    # Locked, so that a content cannot be deleted before its events are stored.
    rows = db.execute(
        select(Content.id, Content.type)
        .where(Content.id.in_(ids), Content.status == Status.PUBLISHED)
        .order_by(Content.id)
        .with_for_update(read=True, key_share=True)
    )
    return {row.id: row.type for row in rows}


def _parse(raw: object) -> EventInput | None:
    try:
        return event_adapter.validate_python(raw)
    except ValidationError:
        return None


def record(
    db: Session, user_id: uuid.UUID, sent_at: datetime, raw_events: Sequence[object]
) -> BatchResult:
    """Store the valid events of a batch, each of them once."""
    _check_consent(db, user_id)
    now = datetime.now(UTC)
    clock_error = now - sent_at
    parsed = [_parse(raw) for raw in raw_events]
    contents = _published(db, {e.content_id for e in parsed if e and e.content_id})

    refused: list[RefusedEvent] = []
    rows = []
    heartbeats: dict[uuid.UUID, watched.Heartbeat] = {}
    for index, event in enumerate(parsed):
        reason: Reason | None = None
        occurred_at = now
        if event is None:
            reason = "invalid"
        else:
            # An offset, not a conversion: the subtraction cannot leave the range of dates.
            age = sent_at - event.occurred_at
            if age > MAX_AGE:
                reason = "too_old"
            elif age < -TOLERANCE:
                reason = "in_the_future"
            else:
                occurred_at = event.occurred_at + clock_error
        if event and event.content_id and reason is None:
            type_ = contents.get(event.content_id)
            if type_ is None:
                reason = "unknown_content"
            elif (
                isinstance(event, PlayerEvent | HeartbeatEvent) and type_ != ContentType.VIDEO
            ) or (isinstance(event, PdfViewEvent) and type_ != ContentType.PDF):
                reason = "invalid"
        if event is None or reason:
            refused.append(RefusedEvent(index=index, reason=reason or "invalid"))
            continue
        occurred_at = min(occurred_at, now)
        rows.append(
            event.model_dump(exclude={"duration_s"})
            | {"user_id": user_id, "occurred_at": occurred_at}
        )
        if isinstance(event, HeartbeatEvent):
            heartbeats[event.id] = watched.Heartbeat(
                content_id=event.content_id,
                start=event.value[0],
                end=event.value[1],
                duration_s=event.duration_s,
                occurred_at=occurred_at,
                session_id=event.session_id,
                recommendation_id=event.recommendation_id,
            )

    stored: set[uuid.UUID] = set()
    if rows:
        # The id is unique for everyone: an event of someone else can never be replaced.
        statement = insert(Event).values(rows).on_conflict_do_nothing(index_elements=[Event.id])
        stored = set(db.scalars(statement.returning(Event.id)))
        watched.add(db, user_id, [h for id_, h in heartbeats.items() if id_ in stored])
    db.commit()
    return BatchResult(stored=len(stored), duplicates=len(rows) - len(stored), refused=refused)
