"""What texts mean, as vectors"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0019"
down_revision: str | None = "0018"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "text_vectors",
        sa.Column("key", sa.LargeBinary(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
        sa.Column("used_on", sa.Date(), server_default=sa.func.current_date(), nullable=False),
        sa.CheckConstraint("octet_length(key) = 32", name="key"),
        sa.CheckConstraint("octet_length(vector) = 1536", name="vector"),
        sa.PrimaryKeyConstraint("key", name="pk_text_vectors"),
    )
    op.create_index("ix_text_vectors_used_on", "text_vectors", ["used_on"])


def downgrade() -> None:
    op.drop_table("text_vectors")
