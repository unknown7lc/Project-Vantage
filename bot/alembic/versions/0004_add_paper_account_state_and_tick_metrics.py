"""add paper_account_state, tick_runs metrics, and drop legacy squareoff key

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-13 17:48:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "paper_account_state",
        sa.Column("profile_id", sa.String(length=32), nullable=False),
        sa.Column(
            "snapshot",
            sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql"),
            nullable=False,
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["profile_id"], ["profiles.id"], name=op.f("fk_paper_account_state_profile_id_profiles")
        ),
        sa.PrimaryKeyConstraint("profile_id", name=op.f("pk_paper_account_state")),
    )

    with op.batch_alter_table("tick_runs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("rss_mb", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("cold_start", sa.Boolean(), nullable=True))

    op.execute("DELETE FROM config_registry WHERE key = 'execution.intraday_squareoff_time'")


def downgrade() -> None:
    with op.batch_alter_table("tick_runs", schema=None) as batch_op:
        batch_op.drop_column("cold_start")
        batch_op.drop_column("rss_mb")

    op.drop_table("paper_account_state")

