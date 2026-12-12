import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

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
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    algorithm: Mapped[str] = mapped_column(String(50))
    version: Mapped[int]  # 1, 2, 3… for each algorithm
    # Complete: defaults are written too, so that changing one later does not change this version.
    params: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(20), server_default=ConfigStatus.DRAFT.value)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
