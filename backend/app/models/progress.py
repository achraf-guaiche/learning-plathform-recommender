import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func, text
from sqlalchemy.dialects.postgresql import NUMMULTIRANGE
from sqlalchemy.dialects.postgresql.ranges import MultiRange
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Progress(Base):
    """Where a learner stopped, to resume there. Shown to that learner only.

    The position is saved without tracking consent. The watched intervals, the duration and the
    completion, which feed recommendations, are filled only with it (services/watched.py).
    """

    __tablename__ = "progress"
    __table_args__ = (
        CheckConstraint("last_position_s >= 0", name="last_position"),
        CheckConstraint("completion BETWEEN 0 AND 1", name="completion"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    content_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    last_position_s: Mapped[int]
    # From the last position, for the learner. Stays true when they watch again.
    finished: Mapped[bool] = mapped_column(server_default=text("false"))
    # In seconds. PostgreSQL merges what overlaps, so a part watched twice is there once.
    watched_intervals: Mapped[MultiRange[Decimal]] = mapped_column(
        NUMMULTIRANGE, server_default=text("'{}'")
    )
    duration_s: Mapped[float | None]
    # Share of unique seconds watched, from 0 to 1. Null: not measured.
    completion: Mapped[float | None]
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
