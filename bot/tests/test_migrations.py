"""The hand-checked migration must produce exactly the schema the ORM models describe."""

from datetime import UTC, datetime

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, insert
from sqlalchemy.exc import IntegrityError

from app.models import Base, Trade


def test_migrations_match_models(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)
    command.upgrade(cfg, "head")

    with create_engine(url).connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == []

    command.downgrade(cfg, "base")


def test_trades_exit_reason_check_constraint(tmp_path):
    url = f"sqlite:///{tmp_path / 'trades_test.db'}"
    cfg = Config("alembic.ini")
    cfg.set_main_option("sqlalchemy.url", url)

    # 1. Upgrade to 0007 (prior to 0008)
    command.upgrade(cfg, "0007")
    engine = create_engine(url)

    now = datetime.now(UTC)
    base_trade_dict = {
        "profile_id": "default",
        "symbol": "EICHERMOT",
        "side": "BUY",
        "quantity": 10,
        "entry_price": 3500.0,
        "exit_price": 3550.0,
        "realized_pnl_paise": 50000,
        "fees_paise": 500,
        "r_multiple": 1.5,
        "strategy": "mean_reversion",
        "horizon": "INTRADAY",
        "mode": "PAPER",
        "opened_at": now,
        "closed_at": now,
    }

    # Under 0007, TIME_STOP should violate check constraint
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                insert(Trade).values(
                    id="t-0007-time-stop",
                    position_id="pos-1",
                    exit_reason="TIME_STOP",
                    **base_trade_dict,
                )
            )

    # 2. Upgrade to head (0008)
    command.upgrade(cfg, "head")

    # TIME_STOP and MAX_HOLD now succeed
    with engine.begin() as conn:
        conn.execute(
            insert(Trade).values(
                id="t-0008-time-stop",
                position_id="pos-2",
                exit_reason="TIME_STOP",
                **base_trade_dict,
            )
        )
        conn.execute(
            insert(Trade).values(
                id="t-0008-max-hold",
                position_id="pos-3",
                exit_reason="MAX_HOLD",
                **base_trade_dict,
            )
        )

    # An invalid exit reason still violates check constraint
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(
                insert(Trade).values(
                    id="t-0008-invalid",
                    position_id="pos-4",
                    exit_reason="INVALID_EXIT",
                    **base_trade_dict,
                )
            )

    # 3. Clean up and test downgrade
    with engine.begin() as conn:
        conn.execute(Trade.__table__.delete())

    command.downgrade(cfg, "base")
