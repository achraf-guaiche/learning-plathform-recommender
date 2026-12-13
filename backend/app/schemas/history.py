import uuid
from datetime import datetime

from pydantic import BaseModel

from app.models import ContentType
from app.schemas.catalog import FeedbackOut, ProgressOut


class HistoryItem(BaseModel):
    content_id: uuid.UUID
    type: ContentType
    # Null when the content is no longer published: it can still be deleted from the history.
    title: str | None
    last_activity_at: datetime
    progress: ProgressOut | None
    feedback: FeedbackOut | None
    # Share of the video really watched, from 0 to 1, and different PDF pages read.
    completion: float | None
    pages_read: int
    # How many actions were recorded, with the person's consent.
    events: int


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    # Lists of suggestions shown to the person: saved too, and deleted with all the history.
    suggestion_lists: int
    total: int
    page: int
    page_size: int


class SearchItem(BaseModel):
    id: uuid.UUID
    text: str
    occurred_at: datetime


class SearchesPage(BaseModel):
    items: list[SearchItem]
    total: int
    page: int
    page_size: int
