"""add earnings_reports table (WP-51)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-22 10:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "earnings_reports",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("event_id", sa.String(length=40), nullable=True),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("fiscal_quarter", sa.String(length=32), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("revenue_cr", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("ebitda_cr", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("pat_cr", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("ebitda_margin_pct", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("yoy_revenue_growth_pct", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("yoy_pat_growth_pct", sa.Numeric(precision=6, scale=2), nullable=False),
        sa.Column("qoq_revenue_growth_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("qoq_pat_growth_pct", sa.Numeric(precision=6, scale=2), nullable=True),
        sa.Column("eps", sa.Numeric(precision=8, scale=2), nullable=True),
        sa.Column("headline_surprise", sa.String(length=16), nullable=False),
        sa.Column("guidance_summary", sa.Text(), nullable=True),
        sa.Column("one_offs", sa.JSON(), nullable=True),
        sa.Column("raw_text_snippet", sa.Text(), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("extraction_model", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "headline_surprise IN ('POSITIVE', 'NEUTRAL', 'NEGATIVE')",
            name=op.f("ck_earnings_reports_headline_surprise"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_earnings_reports")),
        sa.UniqueConstraint(
            "symbol",
            "fiscal_quarter",
            name=op.f("uq_earnings_reports_symbol_fiscal_quarter"),
        ),
    )
    with op.batch_alter_table("earnings_reports", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_earnings_reports_report_date"),
            ["report_date"],
            unique=False,
        )
        batch_op.create_index(
            batch_op.f("ix_earnings_reports_symbol"),
            ["symbol"],
            unique=False,
        )


def downgrade() -> None:
    with op.batch_alter_table("earnings_reports", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_earnings_reports_symbol"))
        batch_op.drop_index(batch_op.f("ix_earnings_reports_report_date"))

    op.drop_table("earnings_reports")
