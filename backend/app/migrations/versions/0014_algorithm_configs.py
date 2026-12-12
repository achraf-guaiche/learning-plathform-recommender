"""Saved versions of algorithm settings"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "algorithm_configs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("algorithm", sa.String(50), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("params", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("version > 0", name="version"),
        sa.CheckConstraint("status IN ('draft', 'live', 'retired')", name="status"),
        sa.ForeignKeyConstraint(
            ["created_by"],
            ["users.id"],
            name="fk_algorithm_configs_created_by_users",
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_algorithm_configs"),
        sa.UniqueConstraint("algorithm", "version", name="uq_algorithm_configs_algorithm_version"),
    )
    # The author may only disappear, when the account is deleted.
    op.execute("""
        CREATE FUNCTION algorithm_configs_keep() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'UPDATE'
                AND (OLD.id, OLD.algorithm, OLD.version, OLD.params, OLD.created_at)
                    = (NEW.id, NEW.algorithm, NEW.version, NEW.params, NEW.created_at)
                AND (NEW.created_by IS NULL OR NEW.created_by IS NOT DISTINCT FROM OLD.created_by)
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'a saved configuration cannot be changed or deleted';
        END $$
    """)
    op.execute("""
        CREATE TRIGGER algorithm_configs_keep BEFORE UPDATE OR DELETE ON algorithm_configs
        FOR EACH ROW EXECUTE FUNCTION algorithm_configs_keep()
    """)
    op.execute("""
        CREATE TRIGGER algorithm_configs_keep_all BEFORE TRUNCATE ON algorithm_configs
        FOR EACH STATEMENT EXECUTE FUNCTION algorithm_configs_keep()
    """)


def downgrade() -> None:
    op.drop_table("algorithm_configs")
    op.execute("DROP FUNCTION algorithm_configs_keep()")
