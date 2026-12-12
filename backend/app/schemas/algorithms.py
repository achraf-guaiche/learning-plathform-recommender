import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from app.models import ConfigStatus


class AlgorithmOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    name: str
    label: str
    family: str
    description: str
    # JSON Schema: default, range and description of each setting. Forms are built from it.
    params_schema: dict[str, Any]


class ConfigInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    algorithm: Annotated[str, Field(max_length=50)]
    # Settings left out take their default.
    params: dict[str, Any] = {}


class ConfigOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    algorithm: str
    version: int
    params: dict[str, Any]
    status: ConfigStatus
    created_at: datetime
