import uuid
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SkipValidation,
    StringConstraints,
    TypeAdapter,
)

MAX_EVENTS = 50
# A heartbeat comes every 10 seconds; the rest is room for fast playback.
MAX_INTERVAL_S = 60

Second = Annotated[float, Field(ge=0, le=24 * 3600, allow_inf_nan=False)]


def _interval(value: list[float]) -> list[float]:
    start, end = value
    if not 0 < end - start <= MAX_INTERVAL_S:
        raise ValueError("not an interval watched in one go")
    return value


class _Event(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    session_id: uuid.UUID
    occurred_at: AwareDatetime
    recommendation_id: uuid.UUID | None = None


class OpenEvent(_Event):
    type: Literal["open"]
    content_id: uuid.UUID
    value: None = None


class SuggestionEvent(_Event):
    type: Literal["impression", "click"]
    content_id: uuid.UUID
    # Without it, nothing tells which algorithm made the suggestion.
    recommendation_id: uuid.UUID
    value: Annotated[
        int, Field(strict=True, ge=1, le=100, description="Position in the list, from 1")
    ]


class PlayerEvent(_Event):
    type: Literal["play", "pause", "seek"]
    content_id: uuid.UUID
    value: Annotated[Second, Field(description="Second of the video")]


class HeartbeatEvent(_Event):
    type: Literal["heartbeat"]
    content_id: uuid.UUID
    value: Annotated[
        list[Second],
        Field(min_length=2, max_length=2, description="Interval watched: first and last second"),
        AfterValidator(_interval),
    ]
    # Length of the video, to know which share was watched. Kept with the progress, not the event.
    duration_s: Annotated[float, Field(gt=0, le=24 * 3600, allow_inf_nan=False)]


class PdfViewEvent(_Event):
    type: Literal["pdf_view"]
    content_id: uuid.UUID
    value: Annotated[int, Field(strict=True, ge=1, le=100_000, description="Page read")]


class FeedbackEvent(_Event):
    type: Literal["favorite", "like", "dislike", "not_interested"]
    content_id: uuid.UUID
    value: Annotated[bool, Field(strict=True, description="On or off")]


class SearchEvent(_Event):
    type: Literal["search"]
    content_id: None = None
    value: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


EventInput = Annotated[
    SuggestionEvent
    | OpenEvent
    | PlayerEvent
    | HeartbeatEvent
    | PdfViewEvent
    | FeedbackEvent
    | SearchEvent,
    Field(discriminator="type"),
]
event_adapter: TypeAdapter[EventInput] = TypeAdapter(EventInput)


class EventBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # Read from the same clock as the events: it tells by how much that clock is wrong.
    sent_at: AwareDatetime
    # Checked one by one by the service, so that an invalid event does not lose the others.
    events: Annotated[list[SkipValidation[EventInput]], Field(min_length=1, max_length=MAX_EVENTS)]


Reason = Literal["invalid", "unknown_content", "too_old", "in_the_future"]


class RefusedEvent(BaseModel):
    index: int
    reason: Reason


class BatchResult(BaseModel):
    stored: int
    # Already received before, or twice in this batch.
    duplicates: int
    refused: list[RefusedEvent]
