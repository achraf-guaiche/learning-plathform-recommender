import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditEntry


def record(
    db: Session,
    *,
    actor_id: uuid.UUID | None,
    action: str,
    target_type: str,
    target_id: object,
    details: dict[str, str] | None = None,
) -> None:
    """Add an entry to the caller's transaction, so both are saved or neither is.

    Pass ids only, never emails: entries cannot be deleted.
    """
    db.add(
        AuditEntry(
            actor_id=actor_id,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details=details or {},
        )
    )
    db.flush()


def list_entries(
    db: Session, limit: int, before: int | None = None
) -> tuple[list[AuditEntry], int | None]:
    """Newest first, with the cursor of the next page."""
    query = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit + 1)
    if before is not None:
        query = query.where(AuditEntry.id < before)
    entries = list(db.scalars(query))
    page = entries[:limit]
    return page, page[-1].id if len(entries) > limit else None
