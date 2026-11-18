"""add news_items and news_scores tables (WP-41, WP-42)

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-18 19:45:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

json_type = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table(
        "news_items",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("title", sa.String(length=512), nullable=False),
        sa.Column("summary", sa.Text(), nullable=True),
        sa.Column("content", sa.Text(), nullable=True),
        sa.Column("url", sa.String(length=1024), nullable=True),
        sa.Column("url_hash", sa.String(length=64), nullable=True),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("primary_ticker", sa.String(length=32), nullable=True),
        sa.Column("tickers", json_type, nullable=False),
        sa.Column("is_relevant", sa.Boolean(), nullable=False),
        sa.Column("is_duplicate", sa.Boolean(), nullable=False),
        sa.Column("duplicate_of_id", sa.String(length=40), nullable=True),
        sa.Column("category", sa.String(length=32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_news_items")),
    )
    with op.batch_alter_table("news_items", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_news_items_fetched_at"), ["fetched_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_news_items_primary_ticker"), ["primary_ticker"], unique=False)
        batch_op.create_index(batch_op.f("ix_news_items_published_at"), ["published_at"], unique=False)
        batch_op.create_index(batch_op.f("ix_news_items_source"), ["source"], unique=False)
        batch_op.create_index(batch_op.f("ix_news_items_url_hash"), ["url_hash"], unique=False)

    op.create_table(
        "news_scores",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("news_id", sa.String(length=40), nullable=False),
        sa.Column("ticker", sa.String(length=32), nullable=False),
        sa.Column("sentiment_score", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.Column("sentiment_label", sa.String(length=16), nullable=False),
        sa.Column("materiality", sa.String(length=16), nullable=False),
        sa.Column("event_type", sa.String(length=32), nullable=False),
        sa.Column("horizon", sa.String(length=16), nullable=False),
        sa.Column("confidence", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.Column("rationale", sa.Text(), nullable=False),
        sa.Column("source_reliability", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "materiality IN ('LOW', 'MEDIUM', 'HIGH')",
            name=op.f("ck_news_scores_materiality"),
        ),
        sa.CheckConstraint(
            "sentiment_label IN ('BULLISH', 'BEARISH', 'NEUTRAL')",
            name=op.f("ck_news_scores_sentiment_label"),
        ),
        sa.ForeignKeyConstraint(
            ["news_id"],
            ["news_items.id"],
            name=op.f("fk_news_scores_news_id_news_items"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_news_scores")),
    )
    with op.batch_alter_table("news_scores", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_news_scores_news_id"), ["news_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_news_scores_ticker"), ["ticker"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("news_scores", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_news_scores_ticker"))
        batch_op.drop_index(batch_op.f("ix_news_scores_news_id"))

    op.drop_table("news_scores")

    with op.batch_alter_table("news_items", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_news_items_url_hash"))
        batch_op.drop_index(batch_op.f("ix_news_items_source"))
        batch_op.drop_index(batch_op.f("ix_news_items_published_at"))
        batch_op.drop_index(batch_op.f("ix_news_items_primary_ticker"))
        batch_op.drop_index(batch_op.f("ix_news_items_fetched_at"))

    op.drop_table("news_items")
