import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.algorithm import ACTIVE, AlgorithmConfig, RunStatus
from app.models.base import Base


class EvaluationConfig(Base):
    """The configurations measured by an evaluation."""

    __tablename__ = "evaluation_configs"

    run_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("evaluation_runs.id", ondelete="CASCADE"), primary_key=True
    )
    config_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("algorithm_configs.id"), primary_key=True, index=True
    )


class EvaluationRun(Base):
    """Configurations compared on the same past data."""

    __tablename__ = "evaluation_runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error"),
        CheckConstraint("part IN ('validation', 'test')", name="part"),
        # One at a time: it uses the same worker as the trainings.
        Index(
            "uq_evaluation_runs_active", text("(true)"), unique=True, postgresql_where=text(ACTIVE)
        ),
        Index("ix_evaluation_runs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    status: Mapped[str] = mapped_column(String(20), server_default=RunStatus.QUEUED.value)
    # Where the lists are measured. Options are chosen on validation; test confirms, once.
    part: Mapped[str] = mapped_column(String(20))
    split: Mapped[str] = mapped_column(String(20))
    k: Mapped[list[int]] = mapped_column(JSONB)
    seed: Mapped[int]
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    duration_s: Mapped[float | None]
    # Peak of the whole process.
    memory_mb: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(String(500))
    # Dates of the split, and how much data each part had.
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    versions: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    configs: Mapped[list[AlgorithmConfig]] = relationship(
        secondary="evaluation_configs",
        lazy="raise",
        order_by=(AlgorithmConfig.algorithm, AlgorithmConfig.version),
    )


class EvaluationResult(Base):
    """One number: a metric of one algorithm, for one group of learners."""

    __tablename__ = "evaluation_results"
    __table_args__ = (
        CheckConstraint("learner_group IN ('all', 'real', 'simulated')", name="learner_group"),
        UniqueConstraint(
            "run_id",
            "config_id",
            "algorithm",
            "learner_group",
            "metric",
            "k",
            name="uq_evaluation_results_number",
            postgresql_nulls_not_distinct=True,
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("evaluation_runs.id", ondelete="CASCADE"))
    # Null for Popularity and Random, which every evaluation measures with their default settings.
    config_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("algorithm_configs.id"))
    algorithm: Mapped[str] = mapped_column(String(50))
    learner_group: Mapped[str] = mapped_column(String(20))
    metric: Mapped[str] = mapped_column(String(50))
    # Length of the list; null for what does not depend on it.
    k: Mapped[int | None]
    value: Mapped[float]
    # 95% interval over learners; null when it has no meaning.
    low: Mapped[float | None]
    high: Mapped[float | None]
    learners: Mapped[int | None]
    # The same learners with this algorithm minus with Popularity, and its interval.
    gain: Mapped[float | None]
    gain_low: Mapped[float | None]
    gain_high: Mapped[float | None]
