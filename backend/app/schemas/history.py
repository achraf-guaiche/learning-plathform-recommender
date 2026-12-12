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


class HistoryPage(BaseModel):
    items: list[HistoryItem]
    total: int
    page: int
    page_size: int
