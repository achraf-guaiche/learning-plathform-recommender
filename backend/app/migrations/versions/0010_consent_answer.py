"""When a learner answered the tracking question, so that a "no" is not asked again"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users", sa.Column("consent_answered_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.execute("UPDATE users SET consent_answered_at = consent_at")
    op.create_check_constraint(
        "consent", "users", "consent_at IS NULL OR consent_answered_at IS NOT NULL"
    )


def downgrade() -> None:
    op.drop_constraint("consent", "users", type_="check")
    op.drop_column("users", "consent_answered_at")
