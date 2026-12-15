import uuid
from collections.abc import Sequence
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query

from app.dependencies import Auth, Db, no_store
from app.models import Content, ContentType, Level
from app.schemas.catalog import (
    ContentDetail,
    ContentPage,
    ContentSummary,
    FeedbackInput,
    FeedbackOut,
    Label,
    ProgressInput,
    ProgressOut,
)
from app.services import catalog, feedback, progress

# Not stored by browsers: answers contain the learner's own progress and feedback.
router = APIRouter(tags=["catalog"], dependencies=[Depends(no_store)])

Many = Query(max_length=20)


def with_own[T: ContentSummary](db: Db, user_id: uuid.UUID, contents: list[T]) -> list[T]:
    """Add this learner's own progress and feedback to these contents."""
    ids = [content.id for content in contents]
    stopped = progress.of_user(db, user_id, ids)
    opinions = feedback.of_user(db, user_id, ids)
    for content in contents:
        if content.id in stopped:
            content.progress = ProgressOut.model_validate(stopped[content.id])
        if content.id in opinions:
            content.feedback = FeedbackOut.model_validate(opinions[content.id])
    return contents


def for_learner[T: ContentSummary](
    db: Db, schema: type[T], user_id: uuid.UUID, contents: Sequence[Content]
) -> list[T]:
    """Contents with this learner's own progress and feedback."""
    return with_own(db, user_id, [schema.model_validate(content) for content in contents])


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
    return ContentPage(
        items=for_learner(db, ContentSummary, current.user.id, items),
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/contents/{content_id}")
def get_content(content_id: uuid.UUID, current: Auth, db: Db) -> ContentDetail:
    content = catalog.get_published(db, content_id)
    if content is None:
        raise HTTPException(404, "This content does not exist")
    return for_learner(db, ContentDetail, current.user.id, [content])[0]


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


@router.put("/contents/{content_id}/feedback")
def save_feedback(content_id: uuid.UUID, body: FeedbackInput, current: Auth, db: Db) -> FeedbackOut:
    """Favorite, like or dislike, rating, not interested. Fields left out do not change."""
    if catalog.get_published(db, content_id) is None:
        raise HTTPException(404, "This content does not exist")
    changes = body.model_dump(exclude_unset=True)
    return FeedbackOut.model_validate(feedback.save(db, current.user.id, content_id, changes))


@router.get("/categories")
def list_categories(_: Auth, db: Db) -> list[Label]:
    return [Label.model_validate(c) for c in catalog.list_categories(db)]


@router.get("/topics")
def list_topics(_: Auth, db: Db) -> list[Label]:
    """The catalog's tags, which learners also choose as interests."""
    return [Label.model_validate(t) for t in catalog.list_tags(db)]
