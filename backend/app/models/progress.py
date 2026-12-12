import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Progress(Base):
    """Where a learner stopped, to resume there. Shown to that learner only.

    Saved without tracking consent, so it holds nothing more. Watched intervals and completion,
    which feed recommendations, need consent and come with FEAT-017.
    """

    __tablename__ = "progress"
    __table_args__ = (CheckConstraint("last_position_s >= 0", name="last_position"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    content_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    last_position_s: Mapped[int]
    # Stays true when the learner watches again.
    finished: Mapped[bool] = mapped_column(server_default=text("false"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
