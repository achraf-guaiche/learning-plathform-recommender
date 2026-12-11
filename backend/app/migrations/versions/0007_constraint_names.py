"""Rename the catalog check constraints whose prefix was doubled (BUG-003)"""

from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

NAMES = ["type", "level", "status", "language", "duration", "published_at"]


def _rename(old: str, new: str) -> None:
    op.execute(f"ALTER TABLE contents RENAME CONSTRAINT {old} TO {new}")


def upgrade() -> None:
    for name in NAMES:
        _rename(f"ck_contents_ck_contents_{name}", f"ck_contents_{name}")


def downgrade() -> None:
    for name in NAMES:
        _rename(f"ck_contents_{name}", f"ck_contents_ck_contents_{name}")
