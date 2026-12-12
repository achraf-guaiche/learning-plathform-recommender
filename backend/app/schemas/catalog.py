import uuid
from datetime import datetime
from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models import ContentType, Level

# Repeated query parameters: ?level=beginner&level=intermediate
Choices = Annotated[list[str], Field(max_length=20)]


class Label(BaseModel):
    """A category or a tag."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    label: str


class ProgressOut(BaseModel):
    """Where the person asking stopped."""

    model_config = ConfigDict(from_attributes=True)

    last_position_s: int
    finished: bool
    updated_at: datetime


class ProgressInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    position_s: Annotated[float, Field(ge=0, le=24 * 3600, allow_inf_nan=False)]
    # As read by the player: the duration typed by an admin can be missing or wrong.
    duration_s: Annotated[float, Field(gt=0, le=24 * 3600, allow_inf_nan=False)]

    @model_validator(mode="after")
    def inside_the_video(self) -> Self:
        if self.position_s > self.duration_s + 1:  # players round differently
            raise ValueError("the position is after the end")
        return self


class FeedbackOut(BaseModel):
    """What the person asking thinks of it."""

    model_config = ConfigDict(from_attributes=True)

    favorite: bool
    like: Annotated[bool | None, Field(description="true: like, false: dislike, null: neither")]
    rating: int | None
    not_interested: bool


class FeedbackInput(BaseModel):
    """Only the fields sent are changed. Null removes a rating, a like or a dislike."""

    model_config = ConfigDict(extra="forbid", strict=True)

    favorite: bool = False
    like: bool | None = None
    rating: Annotated[int | None, Field(ge=1, le=5)] = None
    not_interested: bool = False

    @model_validator(mode="after")
    def something_to_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("nothing to change")
        return self


class FileLink(BaseModel):
    url: str
    expires_at: datetime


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
    progress: ProgressOut | None = None
    feedback: FeedbackOut | None = None


class ContentDetail(ContentSummary):
    transcript: str | None


class ContentPage(BaseModel):
    items: list[ContentSummary]
    total: int
    page: int
    page_size: int
