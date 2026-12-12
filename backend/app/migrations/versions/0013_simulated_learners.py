"""Label simulated learners, who can never log in"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("is_simulated", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_check_constraint(
        "simulated", "users", "NOT is_simulated OR (role = 'learner' AND password_hash = '!')"
    )


def downgrade() -> None:
    # Without the label they would pass for real people.
    op.execute("DELETE FROM users WHERE is_simulated")
    op.drop_constraint("simulated", "users", type_="check")
    op.drop_column("users", "is_simulated")
