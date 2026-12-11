"""Remember the size of each content's file"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("contents", sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))
    # The naming convention adds the "ck_contents_" prefix (see BUG-003).
    op.create_check_constraint("file", "contents", "(file_key IS NULL) = (file_size_bytes IS NULL)")


def downgrade() -> None:
    op.drop_constraint(op.f("ck_contents_file"), "contents", type_="check")
    op.drop_column("contents", "file_size_bytes")
