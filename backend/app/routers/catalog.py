import uuid
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query

from app.dependencies import Auth, Db
from app.models import ContentType, Level
from app.schemas.catalog import ContentDetail, ContentPage, ContentSummary, Label
from app.services import catalog

router = APIRouter(tags=["catalog"])

Many = Query(max_length=20)


@router.get("/contents")
def search_contents(
    _: Auth,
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
    return ContentPage(
        items=[ContentSummary.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/contents/{content_id}")
def get_content(content_id: uuid.UUID, _: Auth, db: Db) -> ContentDetail:
    content = catalog.get_published(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    return ContentDetail.model_validate(content)


@router.get("/categories")
def list_categories(_: Auth, db: Db) -> list[Label]:
    return [Label.model_validate(c) for c in catalog.list_categories(db)]


@router.get("/topics")
def list_topics(_: Auth, db: Db) -> list[Label]:
    """The catalog's tags, which learners also choose as interests."""
    return [Label.model_validate(t) for t in catalog.list_tags(db)]
