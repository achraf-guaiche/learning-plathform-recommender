"""Unique watched time and completion, with the events complete and pdf_view"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

BEFORE = (
    "type IN ('open', 'play', 'pause', 'seek', 'heartbeat', 'favorite', 'like', "
    "'dislike', 'not_interested', 'search')"
)
AFTER = (
    "type IN ('open', 'play', 'pause', 'seek', 'heartbeat', 'complete', 'pdf_view', "
    "'favorite', 'like', 'dislike', 'not_interested', 'search')"
)


def upgrade() -> None:
    op.add_column(
        "progress",
        sa.Column(
            "watched_intervals",
            postgresql.NUMMULTIRANGE(),
            server_default=sa.text("'{}'"),
            nullable=False,
        ),
    )
    op.add_column("progress", sa.Column("duration_s", sa.Float(), nullable=True))
    op.add_column("progress", sa.Column("completion", sa.Float(), nullable=True))
    op.create_check_constraint("completion", "progress", "completion BETWEEN 0 AND 1")
    op.drop_constraint("type", "events", type_="check")
    op.create_check_constraint("type", "events", AFTER)
    op.create_index(
        "uq_events_complete",
        "events",
        ["user_id", "content_id"],
        unique=True,
        postgresql_where=sa.text("type = 'complete'"),
    )


def downgrade() -> None:
    op.drop_index("uq_events_complete", "events")
    op.execute("DELETE FROM events WHERE type IN ('complete', 'pdf_view')")
    op.drop_constraint("type", "events", type_="check")
    op.create_check_constraint("type", "events", BEFORE)
    op.drop_constraint("completion", "progress", type_="check")
    op.drop_column("progress", "completion")
    op.drop_column("progress", "duration_s")
    op.drop_column("progress", "watched_intervals")
