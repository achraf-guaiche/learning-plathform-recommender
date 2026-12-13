import uuid
from datetime import date, datetime
from enum import StrEnum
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

from app.models.base import Base


class ConfigStatus(StrEnum):
    DRAFT = "draft"
    LIVE = "live"
    RETIRED = "retired"


class AlgorithmConfig(Base):
    """A version of an algorithm's settings. A database trigger refuses any change but its status.

    Results refer to a version, so it must always mean the same settings.
    """

    __tablename__ = "algorithm_configs"
    __table_args__ = (
        UniqueConstraint("algorithm", "version", name="uq_algorithm_configs_algorithm_version"),
        CheckConstraint("version > 0", name="version"),
        CheckConstraint("status IN ('draft', 'live', 'retired')", name="status"),
        # Learners get one algorithm at a time.
        Index(
            "uq_algorithm_configs_live",
            "status",
            unique=True,
            postgresql_where=text("status = 'live'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    algorithm: Mapped[str] = mapped_column(String(50))
    version: Mapped[int]  # 1, 2, 3… for each algorithm
    # Complete: defaults are written too, so that changing one later does not change this version.
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Shared by all algorithms (recommenders/options.py), complete too.
    options: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), server_default=ConfigStatus.DRAFT.value)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RunStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"


ACTIVE = "status IN ('queued', 'running')"


class ModelRun(Base):
    """One training of a configuration. The record stays after its model is deleted."""

    __tablename__ = "model_runs"
    __table_args__ = (
        CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error"),
        CheckConstraint("artifact_key IS NULL OR status = 'succeeded'", name="artifact"),
        # One training at a time for each configuration, however many times it is asked.
        Index("uq_model_runs_active", "config_id", unique=True, postgresql_where=text(ACTIVE)),
        # One nightly training for each configuration and night, however many workers there are.
        UniqueConstraint("config_id", "nightly_for", name="uq_model_runs_config_id_nightly_for"),
        Index("ix_model_runs_created_at", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    config_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("algorithm_configs.id"))
    status: Mapped[str] = mapped_column(String(20), server_default=RunStatus.QUEUED.value)
    # The night of an automatic training; null when someone asked for it.
    nightly_for: Mapped[date | None]
    data_cutoff: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Where the model is in storage; null before the end, and once it is deleted.
    artifact_key: Mapped[str | None] = mapped_column(String(200))
    artifact_bytes: Mapped[int | None]
    duration_s: Mapped[float | None]
    # Peak of the whole process.
    memory_mb: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(String(500))
    # What it learned from (Dataset.summary), with the number of simulated learners.
    data: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    versions: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    config: Mapped[AlgorithmConfig] = relationship(lazy="raise")
