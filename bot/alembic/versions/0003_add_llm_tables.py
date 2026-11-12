"""add llm calls and cache tables

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-12 22:20:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "llm_calls",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("prompt_name", sa.String(length=64), nullable=False),
        sa.Column("prompt_version", sa.String(length=16), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(precision=8, scale=6), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('SUCCESS', 'FAILED', 'CACHE_HIT', 'QUOTA_EXCEEDED')",
            name=op.f("ck_llm_calls_status"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_llm_calls")),
    )
    with op.batch_alter_table("llm_calls", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_llm_calls_created_at"), ["created_at"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_llm_calls_created_at_status"), ["created_at", "status"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_llm_calls_prompt_hash"), ["prompt_hash"], unique=False
        )
        batch_op.create_index(
            batch_op.f("ix_llm_calls_prompt_name"), ["prompt_name"], unique=False
        )
        batch_op.create_index(batch_op.f("ix_llm_calls_provider"), ["provider"], unique=False)

    op.create_table(
        "llm_cache",
        sa.Column("prompt_hash", sa.String(length=64), nullable=False),
        sa.Column("prompt_name", sa.String(length=64), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("model", sa.String(length=64), nullable=False),
        sa.Column("response_json", sa.Text(), nullable=False),
        sa.Column("tokens", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint("prompt_hash", name=op.f("pk_llm_cache")),
    )
    with op.batch_alter_table("llm_cache", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_llm_cache_expires_at"), ["expires_at"], unique=False)
        batch_op.create_index(
            batch_op.f("ix_llm_cache_prompt_name"), ["prompt_name"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("llm_cache", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_llm_cache_prompt_name"))
        batch_op.drop_index(batch_op.f("ix_llm_cache_expires_at"))
    op.drop_table("llm_cache")

    with op.batch_alter_table("llm_calls", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_llm_calls_provider"))
        batch_op.drop_index(batch_op.f("ix_llm_calls_prompt_name"))
        batch_op.drop_index(batch_op.f("ix_llm_calls_prompt_hash"))
        batch_op.drop_index(batch_op.f("ix_llm_calls_created_at_status"))
        batch_op.drop_index(batch_op.f("ix_llm_calls_created_at"))
    op.drop_table("llm_calls")

