"""update trades exit_reason check constraint for TIME_STOP and MAX_HOLD

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-20 17:15:00.000000
"""
from collections.abc import Sequence

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("trades", schema=None) as batch_op:
        batch_op.drop_constraint("exit_reason", type_="check")
        batch_op.create_check_constraint(
            "exit_reason",
            "exit_reason IN ("
            "'TARGET_HIT', 'STOP_LOSS', 'MANUAL_SQUAREOFF', "
            "'EOD_SQUAREOFF', 'TIME_STOP', 'MAX_HOLD'"
            ")",
        )


def downgrade() -> None:
    with op.batch_alter_table("trades", schema=None) as batch_op:
        batch_op.drop_constraint("exit_reason", type_="check")
        batch_op.create_check_constraint(
            "exit_reason",
            "exit_reason IN ("
            "'TARGET_HIT', 'STOP_LOSS', 'MANUAL_SQUAREOFF', 'EOD_SQUAREOFF'"
            ")",
        )
