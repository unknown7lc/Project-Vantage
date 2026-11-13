"""WP-22 position accounting. Expected paise values are worked out by hand."""

from dataclasses import FrozenInstanceError
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.paper.accounting import (
    Position,
    close_position,
    market_value_paise,
    open_position,
    unrealized_pnl_paise,
)
from app.paper.common import ExitReason, Horizon, Side

D = Decimal
OPENED = datetime(2026, 11, 12, 4, 0, tzinfo=UTC)
CLOSED = datetime(2026, 11, 12, 5, 0, tzinfo=UTC)


def make(
    side: Side = Side.BUY,
    qty: int = 100,
    entry: str = "1000.00",
    stop: str = "990.00",
    target: str = "1010.00",
    fees: int = 3044,
) -> Position:
    return open_position(
        position_id=1,
        symbol="RELIANCE",
        side=side,
        quantity=qty,
        entry_price=D(entry),
        stop_loss=D(stop),
        target=D(target),
        strategy="test",
        horizon=Horizon.INTRADAY,
        opened_at=OPENED,
        entry_fees_paise=fees,
    )


def close(pos: Position, qty: int, price: str, fees: int, reason=ExitReason.TARGET_HIT):
    return close_position(
        pos,
        quantity=qty,
        exit_price=D(price),
        exit_fees_paise=fees,
        closed_at=CLOSED,
        reason=reason,
    )


def test_open_sets_initial_stop_and_is_immutable():
    pos = make()
    assert pos.initial_stop_loss == D("990.00")
    assert pos.entry_fees_paise == 3044
    with pytest.raises(FrozenInstanceError):
        pos.quantity = 1  # type: ignore[misc]


@pytest.mark.parametrize(
    "kwargs",
    [
        {"stop": "1001.00"},  # long stop above entry
        {"stop": "1000.00"},  # long stop at entry
        {"target": "999.00"},  # long target below entry
        {"side": Side.SELL},  # long-style bracket on a short
        {"qty": 0},
        {"fees": -1},
        {"entry": "0.00", "stop": "-1.00", "target": "1.00"},
        {"stop": "989.995"},  # finer than one paisa
    ],
)
def test_open_rejects_bad_input(kwargs):
    with pytest.raises(ValueError):
        make(**kwargs)


def test_open_rejects_naive_timestamp():
    with pytest.raises(ValueError):
        open_position(
            position_id=1,
            symbol="X",
            side=Side.BUY,
            quantity=1,
            entry_price=D("100.00"),
            stop_loss=D("99.00"),
            target=D("101.00"),
            strategy="t",
            horizon=Horizon.INTRADAY,
            opened_at=datetime(2026, 11, 12, 4, 0),
            entry_fees_paise=0,
        )


def test_long_winner_full_close():
    trade, remaining = close(make(fees=3044), 100, "1010.00", 5300)
    assert remaining is None
    assert trade.side is Side.BUY
    assert trade.exit_reason is ExitReason.TARGET_HIT
    assert trade.quantity == 100
    assert (trade.entry_price, trade.exit_price) == (D("1000.00"), D("1010.00"))
    assert trade.gross_pnl_paise == 100_000  # INR 1,000
    assert trade.fees_paise == 8_344  # 3044 entry + 5300 exit
    assert trade.net_pnl_paise == 91_656
    assert trade.r_multiple == D("0.92")  # 91,656 / 100,000 risk


def test_short_winner_full_close():
    pos = make(side=Side.SELL, qty=50, stop="1010.00", target="990.00", fees=1000)
    trade, remaining = close(pos, 50, "990.00", 1500)
    assert remaining is None
    assert trade.gross_pnl_paise == 50_000  # INR 500
    assert trade.net_pnl_paise == 47_500
    assert trade.r_multiple == D("0.95")  # 47,500 / 50,000 risk


def test_long_loser_is_negative_and_below_minus_one_r_after_fees():
    pos = make(qty=10, fees=500)
    trade, _ = close(pos, 10, "990.00", 600, ExitReason.STOP_LOSS)
    assert trade.gross_pnl_paise == -10_000
    assert trade.net_pnl_paise == -11_100
    assert trade.r_multiple == D("-1.11")
    assert trade.exit_reason is ExitReason.STOP_LOSS


def test_partial_close_then_final_close_splits_entry_fees_exactly():
    pos = make(fees=3001)
    first, remaining = close(pos, 40, "1005.00", 2000)
    assert first.gross_pnl_paise == 20_000
    assert first.fees_paise == 1200 + 2000  # 3001 x 40/100 = 1200.4 rounds to 1200
    assert first.net_pnl_paise == 16_800
    assert first.r_multiple == D("0.42")
    assert remaining is not None
    assert remaining.quantity == 60
    assert remaining.entry_fees_paise == 1801
    assert remaining.id == pos.id
    assert remaining.stop_loss == pos.stop_loss

    second, done = close(remaining, 60, "1010.00", 3000)
    assert done is None
    assert second.gross_pnl_paise == 60_000
    assert second.fees_paise == 1801 + 3000
    assert second.net_pnl_paise == 55_199
    assert second.r_multiple == D("0.92")

    entry_fees_total = (first.fees_paise - 2000) + (second.fees_paise - 3000)
    assert entry_fees_total == 3001


def test_pnl_is_exact_on_tick_prices():
    pos = make(qty=3, entry="2500.05", stop="2490.00", target="2520.00", fees=0)
    trade, _ = close(pos, 3, "2501.10", 0)
    assert trade.gross_pnl_paise == 315  # INR 3.15


@pytest.mark.parametrize("qty", [0, -1, 101])
def test_close_rejects_bad_quantity(qty):
    with pytest.raises(ValueError):
        close(make(), qty, "1005.00", 0)


def test_close_rejects_bad_price_fees_and_naive_timestamp():
    pos = make()
    with pytest.raises(ValueError):
        close(pos, 100, "0.00", 0)
    with pytest.raises(ValueError):
        close(pos, 100, "1005.00", -1)
    with pytest.raises(ValueError):
        close_position(
            pos,
            quantity=100,
            exit_price=D("1005.00"),
            exit_fees_paise=0,
            closed_at=datetime(2026, 11, 12, 5, 0),
            reason=ExitReason.MANUAL_SQUAREOFF,
        )


def test_unrealized_pnl_and_market_value_long():
    pos = make()
    assert unrealized_pnl_paise(pos, D("1005.00")) == 50_000
    assert unrealized_pnl_paise(pos, D("995.00")) == -50_000
    assert market_value_paise(pos, D("1005.00")) == 10_050_000


def test_unrealized_pnl_and_market_value_short():
    pos = make(side=Side.SELL, stop="1010.00", target="990.00")
    assert unrealized_pnl_paise(pos, D("1005.00")) == -50_000
    assert unrealized_pnl_paise(pos, D("995.00")) == 50_000
    assert market_value_paise(pos, D("1005.00")) == -10_050_000