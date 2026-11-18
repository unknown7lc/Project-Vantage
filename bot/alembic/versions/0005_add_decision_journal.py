"""add decision_journal table

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-18 12:00:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "decision_journal",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("symbol", sa.String(length=32), nullable=False),
        sa.Column("strategy", sa.String(length=64), nullable=False),
        sa.Column("action", sa.String(length=20), nullable=False),
        sa.Column("risk_gate_result", sa.String(length=10), nullable=False),
        sa.Column("confidence_score", sa.Numeric(precision=4, scale=2), nullable=False),
        sa.Column("llm_reasoning", sa.Text(), nullable=False),
        sa.Column("profile_id", sa.String(length=32), nullable=False),
        sa.CheckConstraint(
            "action IN ('ENTER_LONG', 'EXIT_SQUAREOFF', 'SKIP_ENTRY')",
            name=op.f("ck_decision_journal_action"),
        ),
        sa.CheckConstraint(
            "risk_gate_result IN ('PASSED', 'BLOCKED')",
            name=op.f("ck_decision_journal_risk_gate_result"),
        ),
        sa.ForeignKeyConstraint(
            ["profile_id"],
            ["profiles.id"],
            name=op.f("fk_decision_journal_profile_id_profiles"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_decision_journal")),
    )
    with op.batch_alter_table("decision_journal", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_decision_journal_profile_id"), ["profile_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_decision_journal_symbol"), ["symbol"], unique=False)
        batch_op.create_index(batch_op.f("ix_decision_journal_ts"), ["ts"], unique=False)
        batch_op.create_index("ix_decision_journal_ts_symbol", ["ts", "symbol"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("decision_journal", schema=None) as batch_op:
        batch_op.drop_index("ix_decision_journal_ts_symbol")
        batch_op.drop_index(batch_op.f("ix_decision_journal_ts"))
        batch_op.drop_index(batch_op.f("ix_decision_journal_symbol"))
        batch_op.drop_index(batch_op.f("ix_decision_journal_profile_id"))

    op.drop_table("decision_journal")
