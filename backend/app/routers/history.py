import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.dependencies import Auth, Db, no_store
from app.models import Status
from app.schemas.catalog import FeedbackOut, ProgressOut
from app.schemas.history import HistoryItem, HistoryPage, SearchesPage, SearchItem
from app.services import history

router = APIRouter(prefix="/me/history", tags=["history"], dependencies=[Depends(no_store)])


@router.get("")
def list_history(
    current: Auth,
    db: Db,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> HistoryPage:
    """What the person asking watched and said, latest first."""
    entries, total = history.list_entries(db, current.user.id, page, page_size)
    items = [
        HistoryItem(
            content_id=entry.content.id,
            type=entry.content.type,
            title=entry.content.title if entry.content.status == Status.PUBLISHED else None,
            last_activity_at=entry.last_activity_at,
            progress=ProgressOut.model_validate(entry.progress) if entry.progress else None,
            feedback=FeedbackOut.model_validate(entry.feedback) if entry.feedback else None,
            completion=entry.progress.completion if entry.progress else None,
            pages_read=entry.pages_read,
            events=entry.events,
        )
        for entry in entries
    ]
    return HistoryPage(
        items=items,
        suggestion_lists=history.count_lists(db, current.user.id),
        total=total,
        page=page,
        page_size=page_size,
    )


@router.delete("", status_code=204)
def delete_history(current: Auth, db: Db) -> None:
    history.forget(db, current.user.id)


@router.get("/searches")
def list_searches(
    current: Auth,
    db: Db,
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> SearchesPage:
    searches, total = history.list_searches(db, current.user.id, page, page_size)
    items = [SearchItem(id=s.id, text=str(s.value), occurred_at=s.occurred_at) for s in searches]
    return SearchesPage(items=items, total=total, page=page, page_size=page_size)


# Before the route below, which would take "searches" for a content id.
@router.delete("/searches", status_code=204)
def delete_searches(current: Auth, db: Db) -> None:
    history.forget_searches(db, current.user.id)


@router.delete("/{content_id}", status_code=204)
def delete_history_item(content_id: uuid.UUID, current: Auth, db: Db) -> None:
    """Same answer when there was nothing to delete."""
    history.forget(db, current.user.id, content_id)
