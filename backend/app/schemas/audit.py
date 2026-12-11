import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditEntryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    occurred_at: datetime
    actor_id: uuid.UUID | None
    action: str
    target_type: str
    target_id: str
    details: dict[str, str]


class AuditPage(BaseModel):
    items: list[AuditEntryOut]
    # Pass it as `before` to read the next page; empty on the last one.
    next_before: int | None
