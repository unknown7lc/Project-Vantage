"""Tests for WP-22b PostgresAccountStore (end-to-end with PaperAccount)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Order, PaperAccountState, Position, Trade
from app.paper.account import EntryOrder, OrderEvent, PaperAccount
from app.paper.common import ExitReason, Horizon, Side
from app.paper.fills import Bar
from app.paper_store import PostgresAccountStore


@dataclass
class _Submitted:
    order_id: int
    order: EntryOrder


@dataclass
class _ExitReq:
    order_id: int
    position_id: int
    symbol: str
    quantity: int
    reason: ExitReason


@dataclass
class _TickResult:
    events: list[OrderEvent]
    submitted: list[_Submitted]
    exit_requests: list[_ExitReq]
    cancelled_order_ids: list[int]


def _bar(ts: datetime, o: str, h: str, low: str, c: str, vol: int = 100000) -> Bar:
    return Bar(
        ts=ts,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=vol,
    )


def _wrap_state(account: PaperAccount, bar_ts: datetime) -> dict[str, Any]:
    return {
        "version": 1,
        "last_bar_ts": bar_ts.isoformat(),
        "account": account.snapshot(),
    }


def test_load_returns_none_then_opaque_state(session_factory):
    store = PostgresAccountStore(session_factory)
    assert store.load("default") is None

    acct = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    t0 = datetime(2026, 11, 13, 4, 0, tzinfo=UTC)
    opaque = _wrap_state(acct, t0)

    store.save("default", opaque, _TickResult([], [], [], []))
    loaded = store.load("default")
    assert loaded == opaque


def test_full_lifecycle_entry_partial_exit_and_target_close(session_factory):
    store = PostgresAccountStore(session_factory)
    # Note: PaperAccount.from_snapshot on main still casts profile_id to int until Shaan's
    # upcoming str refactor merges; numeric string "1" exercises both.
    pid = "1"
    acct = PaperAccount(profile_id=pid, starting_capital_paise=10_000_000)
    t0 = datetime(2026, 11, 13, 4, 0, tzinfo=UTC)

    # 1. Submit entry order
    entry = EntryOrder(
        symbol="RELIANCE",
        side=Side.BUY,
        quantity=10,
        stop_loss=Decimal("2400.00"),
        target=Decimal("2600.00"),
        strategy="trend_breakout",
        horizon=Horizon.INTRADAY,
        limit_price=Decimal("2500.00"),
    )
    oid1 = acct.submit_entry(entry)
    store.save(
        pid,
        _wrap_state(acct, t0),
        _TickResult(
            events=[],
            submitted=[_Submitted(oid1, entry)],
            exit_requests=[],
            cancelled_order_ids=[],
        ),
    )

    with session_factory() as s:
        ord_row = s.get(Order, f"{pid}:{oid1}")
        assert ord_row is not None
        assert ord_row.status == "PENDING"
        assert ord_row.price == Decimal("2500.00")
        assert s.get(Position, f"{pid}:1") is None

    # 2. Entry fills on next bar
    t1 = t0 + timedelta(minutes=1)
    events1 = acct.on_bar("RELIANCE", _bar(t1, "2500.00", "2510.00", "2495.00", "2505.00"))
    assert len(events1) == 1
    assert events1[0].status == "FILLED"

    store.save(
        pid,
        _wrap_state(acct, t1),
        _TickResult(events=events1, submitted=[], exit_requests=[], cancelled_order_ids=[]),
    )

    with session_factory() as s:
        ord_row = s.get(Order, f"{pid}:{oid1}")
        assert ord_row is not None
        assert ord_row.status == "FILLED"
        assert ord_row.filled_price == Decimal("2500.00")
        assert ord_row.fees_paise > 0

        pos_row = s.get(Position, f"{pid}:1")
        assert pos_row is not None
        assert pos_row.symbol == "RELIANCE"
        assert pos_row.quantity == 10
        assert pos_row.strategy == "trend_breakout"
        assert pos_row.horizon == "INTRADAY"

    # 3. Reload account from store and do a partial manual exit (4 shares)
    loaded = store.load(pid)
    assert loaded is not None
    acct2 = PaperAccount.from_snapshot(loaded["account"])

    t2 = t1 + timedelta(minutes=1)
    exit_oid = acct2.request_exit(1, ExitReason.MANUAL_SQUAREOFF, quantity=4)
    store.save(
        pid,
        _wrap_state(acct2, t2),
        _TickResult(
            events=[],
            submitted=[],
            exit_requests=[_ExitReq(exit_oid, 1, "RELIANCE", 4, ExitReason.MANUAL_SQUAREOFF)],
            cancelled_order_ids=[],
        ),
    )

    t3 = t2 + timedelta(minutes=1)
    events2 = acct2.on_bar("RELIANCE", _bar(t3, "2550.00", "2555.00", "2540.00", "2545.00"))
    store.save(
        pid,
        _wrap_state(acct2, t3),
        _TickResult(events=events2, submitted=[], exit_requests=[], cancelled_order_ids=[]),
    )

    with session_factory() as s:
        pos_row = s.get(Position, f"{pid}:1")
        assert pos_row is not None
        assert pos_row.quantity == 6  # reduced from 10 to 6

        trade_row = s.get(Trade, f"{pid}:{exit_oid}")
        assert trade_row is not None
        assert trade_row.quantity == 4
        assert trade_row.exit_reason == "MANUAL_SQUAREOFF"
        assert trade_row.realized_pnl_paise == events2[0].trade.net_pnl_paise

    # 4. Synthetic target hit closes remaining 6 shares
    t4 = t3 + timedelta(minutes=1)
    events3 = acct2.on_bar("RELIANCE", _bar(t4, "2580.00", "2605.00", "2575.00", "2600.00"))
    assert len(events3) == 1
    assert events3[0].trade is not None
    assert events3[0].trade.exit_reason == ExitReason.TARGET_HIT

    store.save(
        pid,
        _wrap_state(acct2, t4),
        _TickResult(events=events3, submitted=[], exit_requests=[], cancelled_order_ids=[]),
    )

    with session_factory() as s:
        assert s.get(Position, f"{pid}:1") is None
        synth_ord = s.get(Order, f"{pid}:{events3[0].order_id}")
        assert synth_ord is not None
        assert synth_ord.status == "FILLED"
        assert synth_ord.order_type == "LIMIT"
        assert synth_ord.price == Decimal("2600.00")
        assert synth_ord.position_id is None  # detached before position delete

        final_trade = s.get(Trade, f"{pid}:{events3[0].order_id}")
        assert final_trade is not None
        assert final_trade.quantity == 6
        assert final_trade.exit_reason == "TARGET_HIT"


def test_cancel_pending_orders_and_multi_profile_isolation(session_factory):
    store = PostgresAccountStore(session_factory)
    t0 = datetime(2026, 11, 13, 4, 0, tzinfo=UTC)

    for prof in ("1", "2"):
        acct = PaperAccount(profile_id=prof, starting_capital_paise=2_500_000)
        entry = EntryOrder(
            symbol="TCS",
            side=Side.BUY,
            quantity=2,
            stop_loss=Decimal("3400.00"),
            target=Decimal("3600.00"),
            strategy="mean_reversion",
            horizon=Horizon.SWING,
            limit_price=Decimal("3500.00"),
        )
        oid = acct.submit_entry(entry)
        store.save(
            prof,
            _wrap_state(acct, t0),
            _TickResult([], [_Submitted(oid, entry)], [], []),
        )

    # Cancel order 1 on profile "1" only
    acct_1 = PaperAccount.from_snapshot(store.load("1")["account"])
    cancelled_count = acct_1.cancel_pending_entries("TCS")
    assert cancelled_count == 1
    store.save(
        "1",
        _wrap_state(acct_1, t0),
        _TickResult([], [], [], cancelled_order_ids=[1]),
    )

    with session_factory() as s:
        assert s.get(Order, "1:1").status == "CANCELLED"
        assert s.get(Order, "2:1").status == "PENDING"


def test_save_rolls_back_atomically_on_error(session_factory):
    store = PostgresAccountStore(session_factory)
    acct = PaperAccount(profile_id="default", starting_capital_paise=10_000_000)
    t0 = datetime(2026, 11, 13, 4, 0, tzinfo=UTC)

    class _BadEvent:
        order_id = 99
        position_id = None
        fees = None
        trade = None
        status = "FILLED"
        symbol = "INFY"
        side = Side.BUY
        order_type = "MARKET"
        quantity = 1
        ts = t0
        fill_price = Decimal("1500.00")
        slippage_bps = Decimal("0.00")
        reject_reason = None

    # Force a DB IntegrityError by violating orders.order_type check constraint
    bad_ev = _BadEvent()
    bad_ev.order_type = "INVALID_TYPE"  # type: ignore[assignment]

    with pytest.raises(IntegrityError):
        store.save(
            "default",
            _wrap_state(acct, t0),
            _TickResult(
                events=[bad_ev],  # type: ignore[list-item]
                submitted=[],
                exit_requests=[],
                cancelled_order_ids=[],
            ),
        )

    with session_factory() as s:
        assert s.get(PaperAccountState, "default") is None
        assert s.get(Order, "default:99") is None
