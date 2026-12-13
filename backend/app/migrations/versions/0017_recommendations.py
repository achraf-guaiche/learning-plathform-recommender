"""Shared list options, one published configuration, and the log of recommendations"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0017"
down_revision: str | None = "0016"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None

# The defaults on the day of this migration, for the versions saved before it.
OPTIONS = (
    '{"top_n": 10, "exclude_completed": true, "diversity_lambda": 0.8, "max_per_category": 4, '
    '"level_filter": "same_or_next", "fallback": "popularity"}'
)

# The function of migration 0014, with or without the new column.
KEEP = """
    CREATE OR REPLACE FUNCTION algorithm_configs_keep() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'UPDATE'
            AND (OLD.id, OLD.algorithm, OLD.version, OLD.params, {old}OLD.created_at)
                = (NEW.id, NEW.algorithm, NEW.version, NEW.params, {new}NEW.created_at)
            AND (NEW.created_by IS NULL OR NEW.created_by IS NOT DISTINCT FROM OLD.created_by)
        THEN
            RETURN NEW;
        END IF;
        RAISE EXCEPTION 'a saved configuration cannot be changed or deleted';
    END $$
"""


def upgrade() -> None:
    op.add_column(
        "algorithm_configs",
        sa.Column(
            "options", postgresql.JSONB(), server_default=sa.text(f"'{OPTIONS}'"), nullable=False
        ),
    )
    op.alter_column("algorithm_configs", "options", server_default=None)
    op.execute(KEEP.format(old="OLD.options, ", new="NEW.options, "))
    op.create_index(
        "uq_algorithm_configs_live",
        "algorithm_configs",
        ["status"],
        unique=True,
        postgresql_where=sa.text("status = 'live'"),
    )
    op.create_table(
        "recommendation_logs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("model_run_id", sa.Uuid(), nullable=True),
        sa.Column("similar_to", sa.Uuid(), nullable=True),
        sa.Column("items", postgresql.JSONB(), nullable=False),
        sa.Column("scores", postgresql.JSONB(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("fallback_items", sa.Integer(), server_default="0", nullable=False),
        sa.Column("problem", sa.String(50), nullable=True),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("source IN ('model', 'mixed', 'popularity', 'similar')", name="source"),
        sa.CheckConstraint("(source = 'similar') = (similar_to IS NOT NULL)", name="similar_to"),
        sa.CheckConstraint("jsonb_array_length(items) = jsonb_array_length(scores)", name="scores"),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name="fk_recommendation_logs_user_id_users",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["model_run_id"],
            ["model_runs.id"],
            name="fk_recommendation_logs_model_run_id_model_runs",
        ),
        sa.ForeignKeyConstraint(
            ["similar_to"],
            ["contents.id"],
            name="fk_recommendation_logs_similar_to_contents",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_recommendation_logs"),
    )
    op.create_index(
        "ix_recommendation_logs_user_id_created_at",
        "recommendation_logs",
        ["user_id", "created_at"],
    )
    for column in ("model_run_id", "similar_to"):
        op.create_index(f"ix_recommendation_logs_{column}", "recommendation_logs", [column])


def downgrade() -> None:
    op.drop_table("recommendation_logs")
    op.drop_index("uq_algorithm_configs_live", "algorithm_configs")
    op.execute(KEEP.format(old="", new=""))
    op.drop_column("algorithm_configs", "options")
