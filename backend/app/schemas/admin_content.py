import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models import ContentType, Level, Status
from app.schemas.catalog import Label

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Slug = Annotated[str, Field(min_length=1, max_length=100)]


class ContentInput(BaseModel):
    """Everything an admin edits in the form. The file is sent separately."""

    model_config = ConfigDict(extra="forbid")

    type: ContentType
    title: Title
    description: Annotated[str, Field(max_length=5_000)] = ""
    transcript: Annotated[str | None, Field(max_length=200_000)] = None
    level: Level
    language: Annotated[str, Field(pattern="^[a-z]{2}$")]
    category_id: Slug
    tag_ids: Annotated[list[Slug], Field(max_length=20)] = []
    duration_s: Annotated[int | None, Field(ge=0, le=24 * 3600)] = None


class AdminContent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: ContentType
    title: str
    description: str
    transcript: str | None
    level: Level
    language: str
    category: Label
    tags: list[Label]
    duration_s: int | None
    status: Status
    has_file: bool
    file_size_bytes: int | None
    published_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AdminContentPage(BaseModel):
    items: list[AdminContent]
    total: int
    page: int
    page_size: int
