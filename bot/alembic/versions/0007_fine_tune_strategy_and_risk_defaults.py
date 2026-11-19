"""fine tune strategy and risk defaults (WP-23 / WP-30)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-19 21:15:00.000000
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Update default and value for max open positions (8 -> 10) to expand universe capacity
    op.execute(
        sa.text(
            "UPDATE config_registry SET value = '10', default_value = '10' "
            "WHERE key = 'risk.max_open_positions'"
        )
    )
    # Tighten mean reversion RSI oversold default (28 -> 25) to avoid counter-trend dips
    op.execute(
        sa.text(
            "UPDATE config_registry SET value = '25', default_value = '25' "
            "WHERE key = 'strategy.mean_reversion.rsi_oversold'"
        )
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE config_registry SET value = '8', default_value = '8' "
            "WHERE key = 'risk.max_open_positions'"
        )
    )
    op.execute(
        sa.text(
            "UPDATE config_registry SET value = '28', default_value = '28' "
            "WHERE key = 'strategy.mean_reversion.rsi_oversold'"
        )
    )
