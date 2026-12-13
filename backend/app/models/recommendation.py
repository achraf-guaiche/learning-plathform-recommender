import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class RecommendationLog(Base):
    """A list shown to a learner who allowed it. Events refer to it by `recommendation_id`."""

    __tablename__ = "recommendation_logs"
    __table_args__ = (
        CheckConstraint("source IN ('model', 'mixed', 'popularity', 'similar')", name="source"),
        CheckConstraint("(source = 'similar') = (similar_to IS NOT NULL)", name="similar_to"),
        CheckConstraint("jsonb_array_length(items) = jsonb_array_length(scores)", name="scores"),
        Index("ix_recommendation_logs_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    # The model that was asked, even when others completed its list. Null when none answered.
    model_run_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("model_runs.id"), index=True)
    # For "Similar content": the content being looked at.
    similar_to: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("contents.id", ondelete="CASCADE"), index=True
    )
    # Content ids in the order shown, and the score of each.
    items: Mapped[list[str]] = mapped_column(JSONB)
    scores: Mapped[list[float]] = mapped_column(JSONB)
    source: Mapped[str] = mapped_column(String(20))
    # How many of the items the fallback added.
    fallback_items: Mapped[int] = mapped_column(server_default=text("0"))
    # Why the published model did not answer (services/serving.py), if so.
    problem: Mapped[str | None] = mapped_column(String(50))
    latency_ms: Mapped[float]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
