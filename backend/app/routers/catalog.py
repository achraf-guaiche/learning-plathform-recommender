import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import Auth, Db, no_store
from app.models import Content, ContentType, Level, Progress
from app.schemas.catalog import (
    ContentDetail,
    ContentPage,
    ContentSummary,
    Label,
    ProgressInput,
    ProgressOut,
)
from app.services import catalog, progress

# Not stored by browsers: answers contain the learner's own progress.
router = APIRouter(tags=["catalog"], dependencies=[Depends(no_store)])

Many = Query(max_length=20)


def _with_progress[T: ContentSummary](
    schema: type[T], content: Content, stopped: Progress | None
) -> T:
    out = schema.model_validate(content)
    out.progress = ProgressOut.model_validate(stopped) if stopped else None
    return out


@router.get("/contents")
def search_contents(
    current: Auth,
    db: Db,
    q: Annotated[str | None, Query(min_length=1, max_length=100)] = None,
    tag: Annotated[list[Annotated[str, Query(max_length=100)]], Many] = [],  # noqa: B006
    category: Annotated[list[Annotated[str, Query(max_length=100)]], Many] = [],  # noqa: B006
    level: Annotated[list[Level], Many] = [],  # noqa: B006
    language: Annotated[list[Annotated[str, Query(pattern="^[a-z]{2}$")]], Many] = [],  # noqa: B006
    type: Annotated[list[ContentType], Many] = [],  # noqa: B006
    page: Annotated[int, Query(ge=1, le=10_000)] = 1,
    page_size: Annotated[int, Query(ge=1, le=50)] = 20,
) -> ContentPage:
    """Published videos and PDFs. Several values of one filter match any of them."""
    search = catalog.Search(q.strip() or None if q else None, tag, category, level, language, type)
    items, total = catalog.search_contents(db, search, page, page_size)
    stopped = progress.of_user(db, current.user.id, [item.id for item in items])
    return ContentPage(
        items=[_with_progress(ContentSummary, item, stopped.get(item.id)) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/contents/{content_id}")
def get_content(content_id: uuid.UUID, current: Auth, db: Db) -> ContentDetail:
    content = catalog.get_published(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    stopped = progress.of_user(db, current.user.id, [content.id])
    return _with_progress(ContentDetail, content, stopped.get(content.id))


@router.put("/contents/{content_id}/progress")
def save_progress(content_id: uuid.UUID, body: ProgressInput, current: Auth, db: Db) -> ProgressOut:
    """Where the learner stopped in a video, to resume there. Past 95% it counts as finished."""
    content = catalog.get_published(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    if content.type != ContentType.VIDEO:
        raise HTTPException(409, "Only videos have a position to resume from")
    saved = progress.save(db, current.user.id, content.id, body.position_s, body.duration_s)
    return ProgressOut.model_validate(saved)


@router.get("/categories")
def list_categories(_: Auth, db: Db) -> list[Label]:
    return [Label.model_validate(c) for c in catalog.list_categories(db)]


@router.get("/topics")
def list_topics(_: Auth, db: Db) -> list[Label]:
    """The catalog's tags, which learners also choose as interests."""
    return [Label.model_validate(t) for t in catalog.list_tags(db)]
