import uuid

from pydantic import BaseModel

from app.schemas.catalog import ContentSummary


class RecommendedItem(BaseModel):
    content_id: uuid.UUID
    score: float
    # Why it is suggested, in a sentence for the learner.
    reason: str
    content: ContentSummary


class Recommendations(BaseModel):
    # To send with the events that follow. Null when nothing is recorded: no consent.
    recommendation_id: uuid.UUID | None
    algorithm: str
    # Null when the list does not come from the published configuration.
    config_version: int | None
    items: list[RecommendedItem]
