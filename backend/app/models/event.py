import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class EventType(StrEnum):
    IMPRESSION = "impression"  # a suggestion was visible
    CLICK = "click"  # a suggestion was opened
    OPEN = "open"  # an item, from anywhere; not in the specification
    PLAY = "play"
    PAUSE = "pause"
    SEEK = "seek"
    HEARTBEAT = "heartbeat"
    COMPLETE = "complete"  # made by the server (services/watched.py)
    PDF_VIEW = "pdf_view"
    FAVORITE = "favorite"
    LIKE = "like"
    DISLIKE = "dislike"
    NOT_INTERESTED = "not_interested"
    SEARCH = "search"


EventValue = float | bool | str | list[float]


class Event(Base):
    """Something a learner did, recorded only with their consent (users.consent_at)."""

    __tablename__ = "events"
    __table_args__ = (
        CheckConstraint(f"type IN ({', '.join(repr(t.value) for t in EventType)})", name="type"),
        CheckConstraint("(type = 'search') = (content_id IS NULL)", name="content"),
        Index(
            "uq_events_complete",
            "user_id",
            "content_id",
            unique=True,
            postgresql_where=text("type = 'complete'"),
        ),
        Index("ix_events_user_id_occurred_at", "user_id", "occurred_at"),
        Index("ix_events_content_id_occurred_at", "content_id", "occurred_at"),
    )

    # Made by the browser, so that sending an event again never counts it twice.
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    content_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE")
    )
    type: Mapped[str] = mapped_column(String(20))
    # Its meaning depends on the type: see schemas/events.py.
    value: Mapped[EventValue | None] = mapped_column(JSONB(none_as_null=True))
    # One visit in one browser tab. Not the login session.
    session_id: Mapped[uuid.UUID]
    # The suggestion that led here, once suggestions exist (FEAT-023).
    recommendation_id: Mapped[uuid.UUID | None]
    # Corrected when the clock of the device is wrong.
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
