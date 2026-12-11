"""Creating, editing, publishing and deleting contents. Admins only."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import IO

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, selectinload

from app.models import Category, Content, Status, Tag
from app.schemas.admin_content import ContentInput
from app.services import audit, files
from app.services.catalog import escape_like


class Refused(Exception):
    """An action that the content's current state does not allow."""

    def __init__(self, status: int, message: str, field: str | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.field = field


def _query() -> Select[Content]:
    return select(Content).options(selectinload(Content.category), selectinload(Content.tags))


def list_contents(
    db: Session, statuses: Sequence[Status], text: str | None, page: int, page_size: int
) -> tuple[list[Content], int]:
    """All contents, drafts and hidden ones included, last changed first."""
    query = _query()
    if statuses:
        query = query.where(Content.status.in_(statuses))
    if text:
        pattern = func.concat("%", func.catalog_fold(escape_like(text)), "%")
        query = query.where(func.catalog_fold(Content.title).like(pattern, escape="\\"))
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    ordered = query.order_by(Content.updated_at.desc(), Content.id)
    return list(db.scalars(ordered.limit(page_size).offset((page - 1) * page_size))), total


def get(db: Session, content_id: uuid.UUID) -> Content | None:
    return db.scalars(_query().where(Content.id == content_id)).one_or_none()


def _apply(db: Session, content: Content, data: ContentInput) -> None:
    if db.get(Category, data.category_id) is None:
        raise Refused(422, "Unknown category", "category_id")
    tag_ids = list(dict.fromkeys(data.tag_ids))
    tags = list(db.scalars(select(Tag).where(Tag.id.in_(tag_ids))))
    if len(tags) != len(tag_ids):
        raise Refused(422, "Unknown tag", "tag_ids")
    if content.has_file and data.type != content.type:
        raise Refused(409, "Remove the file before changing the type: it would not match.")
    content.type = data.type
    content.title = data.title
    content.description = data.description
    content.transcript = data.transcript or None
    content.level = data.level
    content.language = data.language
    content.category_id = data.category_id
    content.tags = sorted(tags, key=lambda tag: tag.label)
    content.duration_s = data.duration_s


def create(db: Session, data: ContentInput) -> Content:
    """A new draft, without a file."""
    content = Content(status=Status.DRAFT, tags=[])
    _apply(db, content, data)
    db.add(content)
    db.commit()
    return get(db, content.id) or content


def update(db: Session, content: Content, data: ContentInput) -> Content:
    _apply(db, content, data)
    content.updated_at = datetime.now(UTC)
    db.commit()
    return content


def attach_file(db: Session, content: Content, file: IO[bytes], size: int) -> Content:
    """Store the file, then point the content at it; the previous file is removed after."""
    key = files.upload(content.id, content.type, file)
    try:
        # Locked, so that two uploads at once cannot leave a file that nothing points to.
        db.refresh(content, with_for_update=True)
        previous = content.file_key
        content.file_key = key
        content.file_size_bytes = size
        content.updated_at = datetime.now(UTC)
        db.commit()
    except Exception:
        db.rollback()
        files.remove(key)
        raise
    if previous != key:
        files.remove(previous)
    return content


def publish(db: Session, content: Content, actor_id: uuid.UUID) -> Content:
    if not content.has_file:
        raise Refused(409, "Add the file before publishing.")
    if content.status != Status.PUBLISHED:
        previous = content.status
        content.status = Status.PUBLISHED
        # A content hidden then published again keeps its first date.
        content.published_at = content.published_at or datetime.now(UTC)
        content.updated_at = datetime.now(UTC)
        audit.record(
            db,
            actor_id=actor_id,
            action="content.published",
            target_type="content",
            target_id=content.id,
            details={"from": previous.value, "to": Status.PUBLISHED.value},
        )
        db.commit()
    return content


def hide(db: Session, content: Content, actor_id: uuid.UUID) -> Content:
    if content.status != Status.PUBLISHED:
        raise Refused(409, "Only published content can be hidden.")
    content.status = Status.HIDDEN
    content.updated_at = datetime.now(UTC)
    audit.record(
        db,
        actor_id=actor_id,
        action="content.hidden",
        target_type="content",
        target_id=content.id,
        details={"from": Status.PUBLISHED.value, "to": Status.HIDDEN.value},
    )
    db.commit()
    return content


def delete(db: Session, content: Content, actor_id: uuid.UUID) -> None:
    key = content.file_key
    audit.record(
        db,
        actor_id=actor_id,
        action="content.deleted",
        target_type="content",
        target_id=content.id,
        details={"from": content.status.value},
    )
    db.delete(content)
    db.commit()
    files.remove(key)
