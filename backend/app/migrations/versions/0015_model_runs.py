"""Trainings of saved configurations"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: Sequence[str] | None = None
depends_on: Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "model_runs",
        sa.Column("id", sa.Uuid(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column("config_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(20), server_default="queued", nullable=False),
        sa.Column("nightly_for", sa.Date(), nullable=True),
        sa.Column("data_cutoff", sa.DateTime(timezone=True), nullable=False),
        sa.Column("artifact_key", sa.String(200), nullable=True),
        sa.Column("artifact_bytes", sa.Integer(), nullable=True),
        sa.Column("duration_s", sa.Float(), nullable=True),
        sa.Column("memory_mb", sa.Integer(), nullable=True),
        sa.Column("error", sa.String(500), nullable=True),
        sa.Column("data", postgresql.JSONB(), nullable=True),
        sa.Column("versions", postgresql.JSONB(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('queued', 'running', 'succeeded', 'failed')", name="status"),
        sa.CheckConstraint("(status = 'failed') = (error IS NOT NULL)", name="error"),
        sa.CheckConstraint("artifact_key IS NULL OR status = 'succeeded'", name="artifact"),
        sa.ForeignKeyConstraint(
            ["config_id"],
            ["algorithm_configs.id"],
            name="fk_model_runs_config_id_algorithm_configs",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_model_runs"),
        sa.UniqueConstraint("config_id", "nightly_for", name="uq_model_runs_config_id_nightly_for"),
    )
    op.create_index(
        "uq_model_runs_active",
        "model_runs",
        ["config_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('queued', 'running')"),
    )
    op.create_index("ix_model_runs_created_at", "model_runs", ["created_at"])


def downgrade() -> None:
    op.drop_table("model_runs")
