"""Every admin route is mounted on this router, so none can be left open by mistake."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies import Db, no_store, require_admin, require_developer
from app.schemas.audit import AuditEntryOut, AuditPage
from app.services import audit

# Developers and admins by default; add require_admin to a route to restrict it further.
router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(require_developer), Depends(no_store)],
)


@router.get("/audit-log", dependencies=[Depends(require_admin)])
def audit_log(
    db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    before: Annotated[int | None, Query(ge=1, le=2**63 - 1)] = None,
) -> AuditPage:
    entries, next_before = audit.list_entries(db, limit, before)
    return AuditPage(
        items=[AuditEntryOut.model_validate(entry) for entry in entries], next_before=next_before
    )
