import uuid
from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base


class ContentType(StrEnum):
    VIDEO = "video"
    PDF = "pdf"


class Level(StrEnum):
    """In order: the recommender's level filter uses "same or next"."""

    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class Status(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    HIDDEN = "hidden"


def _text_enum(enum: type[StrEnum]) -> Enum:
    # Text with a check rather than a PostgreSQL enum, which is hard to change later.
    return Enum(
        enum, native_enum=False, length=20, values_callable=lambda items: [i.value for i in items]
    )


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)  # a slug, such as "mathematics"
    label: Mapped[str] = mapped_column(String(100))


class Tag(Base):
    """Also the topics a learner chooses at sign-up: users.interests holds tag ids."""

    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(100), primary_key=True)
    label: Mapped[str] = mapped_column(String(100))


content_tags = Table(
    "content_tags",
    Base.metadata,
    Column("content_id", ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id", ondelete="RESTRICT"), primary_key=True, index=True),
)


class Content(Base):
    __tablename__ = "contents"
    __table_args__ = (
        CheckConstraint("type IN ('video', 'pdf')", name="type"),
        CheckConstraint("level IN ('beginner', 'intermediate', 'advanced')", name="level"),
        CheckConstraint("status IN ('draft', 'published', 'hidden')", name="status"),
        CheckConstraint("language ~ '^[a-z]{2}$'", name="language"),
        CheckConstraint("duration_s >= 0", name="duration"),
        CheckConstraint("(file_key IS NULL) = (file_size_bytes IS NULL)", name="file"),
        CheckConstraint("status <> 'published' OR published_at IS NOT NULL", name="published_at"),
        Index("ix_contents_status_published_at", "status", "published_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        primary_key=True, server_default=text("gen_random_uuid()")
    )
    type: Mapped[ContentType] = mapped_column(_text_enum(ContentType))
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, server_default="")
    transcript: Mapped[str | None] = mapped_column(Text)
    level: Mapped[Level] = mapped_column(_text_enum(Level))
    language: Mapped[str] = mapped_column(String(2))  # ISO 639-1, such as "fr"
    category_id: Mapped[str] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), index=True
    )
    duration_s: Mapped[int | None] = mapped_column(Integer)
    # Where the file is in storage. Never sent to browsers: they get signed links.
    file_key: Mapped[str | None] = mapped_column(String(512))
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[Status] = mapped_column(_text_enum(Status), server_default=Status.DRAFT.value)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    category: Mapped[Category] = relationship(lazy="raise")
    tags: Mapped[list[Tag]] = relationship(secondary=content_tags, order_by=Tag.label, lazy="raise")

    @property
    def has_file(self) -> bool:
        return self.file_key is not None

    def __repr__(self) -> str:
        return f"<Content {self.id} {self.type} {self.status}>"


# Title search ignoring case and accents. catalog_fold is defined in migration 0005.
Index(
    "ix_contents_title_search",
    func.catalog_fold(Content.title).label("folded_title"),
    postgresql_using="gin",
    postgresql_ops={"folded_title": "gin_trgm_ops"},
)
