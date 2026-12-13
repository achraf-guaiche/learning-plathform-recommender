"""Searching the published catalog."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Category, Content, ContentType, Level, Status, Tag, content_tags


@dataclass(frozen=True)
class Search:
    """Within one criterion any value matches; criteria combine with AND."""

    text: str | None = None
    tags: Sequence[str] = field(default_factory=list)
    categories: Sequence[str] = field(default_factory=list)
    levels: Sequence[Level] = field(default_factory=list)
    languages: Sequence[str] = field(default_factory=list)
    types: Sequence[ContentType] = field(default_factory=list)


def escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _published() -> Select[Content]:
    return select(Content).where(Content.status == Status.PUBLISHED)


def _filtered(search: Search) -> Select[Content]:
    query = _published()
    if search.text:
        pattern = func.concat("%", func.catalog_fold(escape_like(search.text)), "%")
        query = query.where(func.catalog_fold(Content.title).like(pattern, escape="\\"))
    if search.tags:
        tagged = select(content_tags.c.content_id).where(content_tags.c.tag_id.in_(search.tags))
        query = query.where(Content.id.in_(tagged))
    if search.categories:
        query = query.where(Content.category_id.in_(search.categories))
    if search.levels:
        query = query.where(Content.level.in_(search.levels))
    if search.languages:
        query = query.where(Content.language.in_(search.languages))
    if search.types:
        query = query.where(Content.type.in_(search.types))
    return query


def _with_labels(query: Select[Content]) -> Select[Content]:
    return query.options(selectinload(Content.category), selectinload(Content.tags))


def search_contents(
    db: Session, search: Search, page: int, page_size: int
) -> tuple[list[Content], int]:
    """One page of results, newest first, and the total number of matches."""
    query = _filtered(search)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    # The id breaks ties, so that pages never overlap or skip an item.
    ordered = query.order_by(Content.published_at.desc(), Content.id)
    items = db.scalars(_with_labels(ordered).limit(page_size).offset((page - 1) * page_size))
    return list(items), total


def get_published(db: Session, content_id: uuid.UUID) -> Content | None:
    """None for drafts and hidden items too: learners cannot tell them from missing ones."""
    query = _with_labels(_published().where(Content.id == content_id))
    return db.scalars(query).one_or_none()


def published_by_id(db: Session, ids: Sequence[uuid.UUID]) -> dict[uuid.UUID, Content]:
    contents = db.scalars(_with_labels(_published().where(Content.id.in_(ids))))
    return {content.id: content for content in contents}


def list_categories(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).order_by(Category.label)))


def list_tags(db: Session) -> list[Tag]:
    return list(db.scalars(select(Tag).order_by(Tag.label)))


def unknown_tags(db: Session, ids: Sequence[str]) -> set[str]:
    known = db.scalars(select(Tag.id).where(Tag.id.in_(ids)))
    return set(ids) - set(known)
