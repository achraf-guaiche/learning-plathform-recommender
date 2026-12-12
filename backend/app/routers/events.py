from fastapi import APIRouter, Depends, HTTPException

from app.dependencies import Auth, Db, no_store
from app.schemas.events import BatchResult, EventBatch
from app.services import events, rate_limit

router = APIRouter(prefix="/events", tags=["events"], dependencies=[Depends(no_store)])


@router.post("/batch")
def record_events(body: EventBatch, current: Auth, db: Db) -> BatchResult:
    """What the learner did, in order. Sending a batch again is safe: each event is stored once.

    Answers 403 without consent, and 200 even if some events are refused.
    """
    rate_limit.EVENTS.hit(str(current.user.id))
    try:
        return events.record(db, current.user.id, body.sent_at, body.events)
    except events.NoConsent:
        raise HTTPException(403, "Recording is not allowed by this account") from None
