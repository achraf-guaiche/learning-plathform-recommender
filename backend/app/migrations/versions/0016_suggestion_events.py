"""Events about suggestions: shown (impression) and opened (click)"""

from collections.abc import Sequence

from alembic import op

revision: str = "0016"
down_revision: str | None = "0015"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

BEFORE = (
    "type IN ('open', 'play', 'pause', 'seek', 'heartbeat', 'complete', 'pdf_view', "
    "'favorite', 'like', 'dislike', 'not_interested', 'search')"
)
AFTER = (
    "type IN ('impression', 'click', 'open', 'play', 'pause', 'seek', 'heartbeat', 'complete', "
    "'pdf_view', 'favorite', 'like', 'dislike', 'not_interested', 'search')"
)


def upgrade() -> None:
    op.drop_constraint("type", "events", type_="check")
    op.create_check_constraint("type", "events", AFTER)


def downgrade() -> None:
    op.execute("DELETE FROM events WHERE type IN ('impression', 'click')")
    op.drop_constraint("type", "events", type_="check")
    op.create_check_constraint("type", "events", BEFORE)
