"""add earnings_events table (WP-50)

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-21 13:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "earnings_events",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("company_name", sa.String(length=256), nullable=False),
        sa.Column("announcement_date", sa.Date(), nullable=False),
        sa.Column("fiscal_quarter", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("blackout_active", sa.Boolean(), nullable=False),
        sa.Column("blackout_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("blackout_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consensus_eps", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("actual_eps", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("surprise_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("post_earnings_move_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("llm_summary", sa.Text(), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("raw_announcement_id", sa.String(length=40), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('UPCOMING', 'ANNOUNCED', 'BLACKOUT_ACTIVE')",
            name=op.f("ck_earnings_events_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_earnings_events")),
        sa.UniqueConstraint(
            "symbol",
            "fiscal_quarter",
            name=op.f("uq_earnings_events_symbol_fiscal_quarter"),
        ),
    )
    with op.batch_alter_table("earnings_events", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_earnings_events_announcement_date"),
            ["announcement_date"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_earnings_events_symbol"),
            ["symbol"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("earnings_events", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_earnings_events_symbol"))
        batch_op.drop_index(batch_op.f("ix_earnings_events_announcement_date"))

    op.drop_table("earnings_events")
