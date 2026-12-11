"""Catalog: contents, categories and tags; the sign-up topics become tags"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

# Copied here, not imported: a migration must not change when the code does.
TAGS = {
    "programming": "Programming",
    "data-science": "Data science",
    "artificial-intelligence": "Artificial intelligence",
    "web-development": "Web development",
    "mathematics": "Mathematics",
    "sciences": "Sciences",
    "languages": "Languages",
    "business": "Business",
    "design": "Design",
    "history": "History",
    "health": "Health",
    "personal-development": "Personal development",
}
CATEGORIES = {
    "computer-science": "Computer science",
    "mathematics": "Mathematics",
    "sciences": "Sciences",
    "languages": "Languages",
    "business": "Business",
    "arts-and-humanities": "Arts and humanities",
    "health": "Health",
    "personal-development": "Personal development",
}


def upgrade() -> None:
    # Both are trusted extensions: the database owner may create them.
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    # unaccent() is not marked immutable, so it cannot be indexed directly. This wrapper names its
    # dictionary explicitly, which makes the result fixed for a given input.
    op.execute(
        """
        CREATE FUNCTION catalog_fold(value text) RETURNS text
        LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
        RETURN lower(public.unaccent('public.unaccent'::regdictionary, value))
        """
    )

    categories = op.create_table(
        "categories",
        sa.Column("id", sa.String(100), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_categories"),
    )
    tags = op.create_table(
        "tags",
        sa.Column("id", sa.String(100), nullable=False),
        sa.Column("label", sa.String(100), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_tags"),
    )
    op.bulk_insert(categories, [{"id": k, "label": v} for k, v in CATEGORIES.items()])
    op.bulk_insert(tags, [{"id": k, "label": v} for k, v in TAGS.items()])

    op.create_table(
        "contents",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), server_default="", nullable=False),
        sa.Column("transcript", sa.Text(), nullable=True),
        sa.Column("level", sa.String(20), nullable=False),
        sa.Column("language", sa.String(2), nullable=False),
        sa.Column("category_id", sa.String(100), nullable=False),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("file_key", sa.String(512), nullable=True),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("type IN ('video', 'pdf')", name="ck_contents_type"),
        sa.CheckConstraint(
            "level IN ('beginner', 'intermediate', 'advanced')", name="ck_contents_level"
        ),
        sa.CheckConstraint("status IN ('draft', 'published', 'hidden')", name="ck_contents_status"),
        sa.CheckConstraint("language ~ '^[a-z]{2}$'", name="ck_contents_language"),
        sa.CheckConstraint("duration_s >= 0", name="ck_contents_duration"),
        sa.CheckConstraint(
            "status <> 'published' OR published_at IS NOT NULL", name="ck_contents_published_at"
        ),
        sa.ForeignKeyConstraint(
            ["category_id"],
            ["categories.id"],
            name="fk_contents_category_id_categories",
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_contents"),
    )
    op.create_index("ix_contents_category_id", "contents", ["category_id"])
    op.create_index("ix_contents_status_published_at", "contents", ["status", "published_at"])
    op.create_index(
        "ix_contents_title_search",
        "contents",
        [sa.func.catalog_fold(sa.column("title")).label("folded_title")],
        postgresql_using="gin",
        postgresql_ops={"folded_title": "gin_trgm_ops"},
    )

    op.create_table(
        "content_tags",
        sa.Column("content_id", sa.Uuid(), nullable=False),
        sa.Column("tag_id", sa.String(100), nullable=False),
        sa.ForeignKeyConstraint(
            ["content_id"],
            ["contents.id"],
            name="fk_content_tags_content_id_contents",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tag_id"], ["tags.id"], name="fk_content_tags_tag_id_tags", ondelete="RESTRICT"
        ),
        sa.PrimaryKeyConstraint("content_id", "tag_id", name="pk_content_tags"),
    )
    op.create_index("ix_content_tags_tag_id", "content_tags", ["tag_id"])


def downgrade() -> None:
    op.drop_table("content_tags")
    op.drop_table("contents")
    op.drop_table("tags")
    op.drop_table("categories")
    op.execute("DROP FUNCTION catalog_fold(text)")
    # The extensions stay: other objects may use them, and they hold no data.
