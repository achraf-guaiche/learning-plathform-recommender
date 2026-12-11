import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.models import ContentType, Level

# Repeated query parameters: ?level=beginner&level=intermediate
Choices = Annotated[list[str], Field(max_length=20)]


class Label(BaseModel):
    """A category or a tag."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    label: str


class ContentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    type: ContentType
    title: str
    description: str
    level: Level
    language: str
    category: Label
    tags: list[Label]
    duration_s: int | None
    published_at: datetime


class ContentDetail(ContentSummary):
    transcript: str | None


class ContentPage(BaseModel):
    items: list[ContentSummary]
    total: int
    page: int
    page_size: int
