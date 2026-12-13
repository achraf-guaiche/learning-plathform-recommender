import uuid
from datetime import date, datetime
from typing import Annotated, Any, Self

from pydantic import BaseModel, ConfigDict, Field

from app.models import ConfigStatus, ModelRun, RunStatus


class AlgorithmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    label: str
    family: str
    description: str
    # JSON Schema: default, range and description of each setting. Forms are built from it.
    params_schema: dict[str, Any]
    # The same for every algorithm: how scores become a list.
    options_schema: dict[str, Any]


class ConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithm: Annotated[str, Field(max_length=50)]
    # Settings left out take their default.
    params: dict[str, Any] = {}
    options: dict[str, Any] = {}


class ConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    algorithm: str
    version: int
    params: dict[str, Any]
    options: dict[str, Any]
    status: ConfigStatus
    created_at: datetime


class ModelRunOut(BaseModel):
    id: uuid.UUID
    config_id: uuid.UUID
    algorithm: str
    version: int
    status: RunStatus
    # The night of an automatic training; null when someone asked for it.
    nightly_for: date | None
    # It learned from nothing later than this.
    data_cutoff: datetime
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    error: str | None
    duration_s: float | None
    memory_mb: int | None
    model_bytes: int | None
    # False before the end, after a failure, and once the model was replaced and deleted.
    has_model: bool
    data: dict[str, Any] | None
    versions: dict[str, str] | None

    @classmethod
    def of(cls, run: ModelRun) -> Self:
        return cls(
            id=run.id,
            config_id=run.config_id,
            algorithm=run.config.algorithm,
            version=run.config.version,
            status=RunStatus(run.status),
            nightly_for=run.nightly_for,
            data_cutoff=run.data_cutoff,
            created_at=run.created_at,
            started_at=run.started_at,
            finished_at=run.finished_at,
            error=run.error,
            duration_s=run.duration_s,
            memory_mb=run.memory_mb,
            model_bytes=run.artifact_bytes,
            has_model=run.artifact_key is not None,
            data=run.data,
            versions=run.versions,
        )


class ModelRunPage(BaseModel):
    items: list[ModelRunOut]
    total: int
    page: int
    page_size: int
