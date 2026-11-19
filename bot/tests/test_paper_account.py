"""WP-22 paper account. Gross P&L is worked out by hand; fees come from compute_fees."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.paper.account import EntryOrder, PaperAccount
from app.paper.common import ExitReason, Horizon, OrderType, Side
from app.paper.fees import compute_fees
from app.paper.fills import Bar, FillModel
from app.paper.slippage import SlippageModel

D = Decimal
BASE = datetime(2026, 11, 12, 4, 0, tzinfo=UTC)  # 09:30 IST
CAPITAL = 10_000_000  # INR 1,00,000
FLAT = FillModel(slippage=SlippageModel(bps=D("0")))
ENTRY_TURNOVER = 5_000_000  # 50 shares at INR 1,000


def bar(minute: int, o: str, h: str, low: str, c: str) -> Bar:
    return Bar(
        ts=BASE + timedelta(minutes=minute),
        open=D(o),
        high=D(h),
        low=D(low),
        close=D(c),
        volume=1000,
    )


def order(
    qty: int = 50,
    stop: str = "990.00",
    target: str = "1010.00",
    limit: str | None = None,
    symbol: str = "RELIANCE",
    horizon: Horizon = Horizon.INTRADAY,
    side: Side = Side.BUY,
) -> EntryOrder:
    return EntryOrder(
        symbol=symbol,
        side=side,
        quantity=qty,
        stop_loss=D(stop),
        target=D(target),
        strategy="test",
        horizon=horizon,
        limit_price=None if limit is None else D(limit),
    )


def flat_account() -> PaperAccount:
    return PaperAccount("default", CAPITAL, fill_model=FLAT)


def open_standard() -> PaperAccount:
    """A flat-fill account holding 50 RELIANCE long from INR 1,000; last close 1,003."""
    acct = flat_account()
    acct.submit_entry(order())
    acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    return acct


def test_market_entry_fills_at_open_and_updates_cash():
    acct = flat_account()
    order_id = acct.submit_entry(order())
    events = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert order_id == 1
    assert len(events) == 1
    e = events[0]
    assert (e.status, e.side, e.order_type) == ("FILLED", Side.BUY, OrderType.MARKET)
    assert (e.fill_price, e.quantity, e.position_id, e.trade) == (D("1000.00"), 50, 1, None)
    fees = compute_fees(Side.BUY, Horizon.INTRADAY, ENTRY_TURNOVER)
    assert e.fees == fees
    assert acct.cash_paise == CAPITAL - ENTRY_TURNOVER - fees.total
    assert acct.positions[1].entry_fees_paise == fees.total
    assert acct.total_fees_paise == fees.total


def test_default_slippage_applies_to_market_entry():
    acct = PaperAccount("default", CAPITAL)
    acct.submit_entry(order())
    (e,) = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert (e.fill_price, e.slippage_bps) == (D("1000.50"), D("5.00"))
    fees = compute_fees(Side.BUY, Horizon.INTRADAY, 5_002_500)
    assert acct.cash_paise == CAPITAL - 5_002_500 - fees.total


def test_insufficient_cash_is_rejected_without_touching_cash():
    acct = flat_account()
    acct.submit_entry(order(qty=100))  # INR 1,00,000 plus fees exceeds the capital
    (e,) = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert (e.status, e.reject_reason, e.fill_price) == ("REJECTED", "INSUFFICIENT_CASH", None)
    assert acct.cash_paise == CAPITAL
    assert not acct.positions


def test_invalid_bracket_is_rejected_at_fill():
    acct = flat_account()
    acct.submit_entry(order(target="1000.00"))  # target equals the fill price
    (e,) = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert (e.status, e.reject_reason) == ("REJECTED", "INVALID_BRACKET")
    assert acct.cash_paise == CAPITAL
    assert not acct.positions


def test_second_entry_for_same_symbol_and_horizon_is_rejected():
    acct = flat_account()
    acct.submit_entry(order(qty=20))
    acct.submit_entry(order(qty=20))
    events = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert [ev.status for ev in events] == ["FILLED", "REJECTED"]
    assert events[1].reject_reason == "POSITION_EXISTS"
    assert len(acct.positions) == 1


def test_bars_for_other_symbols_leave_pending_orders_alone():
    acct = flat_account()
    acct.submit_entry(order(symbol="TCS"))
    assert acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00")) == []
    assert acct.pending_entry_count == 1


def test_target_hit_round_trip():
    acct = open_standard()
    (e,) = acct.on_bar("RELIANCE", bar(1, "1005.00", "1011.00", "1004.00", "1010.00"))
    assert (e.status, e.side, e.order_type) == ("FILLED", Side.SELL, OrderType.LIMIT)
    assert (e.exit_reason, e.fill_price) == (ExitReason.TARGET_HIT, D("1010.00"))
    entry_fees = compute_fees(Side.BUY, Horizon.INTRADAY, ENTRY_TURNOVER)
    exit_fees = compute_fees(Side.SELL, Horizon.INTRADAY, 5_050_000)
    assert e.fees == exit_fees
    trade = e.trade
    assert trade.gross_pnl_paise == 50_000  # INR 500
    assert trade.fees_paise == entry_fees.total + exit_fees.total
    assert trade.net_pnl_paise == 50_000 - trade.fees_paise
    assert acct.cash_paise == CAPITAL + trade.net_pnl_paise
    assert acct.realized_net_pnl_paise == trade.net_pnl_paise
    assert acct.total_fees_paise == trade.fees_paise
    assert not acct.positions
    assert acct.equity_paise() == acct.cash_paise


def test_stop_loss_exit():
    acct = open_standard()
    (e,) = acct.on_bar("RELIANCE", bar(1, "1000.00", "1001.00", "989.00", "991.00"))
    assert (e.exit_reason, e.order_type, e.fill_price) == (
        ExitReason.STOP_LOSS,
        OrderType.STOP_LOSS,
        D("990.00"),
    )
    assert e.trade.gross_pnl_paise == -50_000
    assert acct.cash_paise == CAPITAL + e.trade.net_pnl_paise


def test_market_entry_can_be_stopped_out_on_its_own_bar():
    acct = flat_account()
    acct.submit_entry(order())
    events = acct.on_bar("RELIANCE", bar(0, "1000.00", "1002.00", "988.00", "990.00"))
    assert [ev.status for ev in events] == ["FILLED", "FILLED"]
    assert events[0].trade is None
    assert events[1].exit_reason is ExitReason.STOP_LOSS
    assert not acct.positions


def test_limit_entry_waits_fills_and_skips_bracket_on_its_fill_bar():
    acct = flat_account()
    order_id = acct.submit_entry(order(limit="995.00"))
    assert acct.on_bar("RELIANCE", bar(0, "1000.00", "1001.00", "996.00", "998.00")) == []
    assert acct.pending_entry_count == 1

    events = acct.on_bar("RELIANCE", bar(1, "1000.00", "1001.00", "989.00", "992.00"))
    assert len(events) == 1  # the stop is not checked on the bar a limit order fills
    assert (events[0].order_id, events[0].order_type) == (order_id, OrderType.LIMIT)
    assert (events[0].fill_price, events[0].slippage_bps) == (D("995.00"), D("0.00"))
    assert acct.pending_entry_count == 0
    assert len(acct.positions) == 1

    (exit_event,) = acct.on_bar("RELIANCE", bar(2, "991.00", "992.00", "989.00", "990.00"))
    assert exit_event.exit_reason is ExitReason.STOP_LOSS


def test_exit_request_fills_at_next_bar_open():
    acct = open_standard()
    exit_id = acct.request_exit(1, ExitReason.EOD_SQUAREOFF)
    assert acct.pending_exit_count == 1
    (e,) = acct.on_bar("RELIANCE", bar(1, "1003.00", "1005.00", "1001.00", "1004.00"))
    assert (e.order_id, e.order_type) == (exit_id, OrderType.MARKET)
    assert (e.exit_reason, e.fill_price) == (ExitReason.EOD_SQUAREOFF, D("1003.00"))
    assert e.trade.gross_pnl_paise == 15_000  # INR 150
    assert acct.pending_exit_count == 0
    assert not acct.positions


def test_partial_exit_request_leaves_the_rest_open():
    acct = open_standard()
    acct.request_exit(1, ExitReason.MANUAL_SQUAREOFF, quantity=20)
    (e,) = acct.on_bar("RELIANCE", bar(1, "1003.00", "1005.00", "1001.00", "1004.00"))
    assert (e.quantity, e.trade.quantity) == (20, 20)
    assert acct.positions[1].quantity == 30


def test_exit_request_for_a_position_stopped_out_meanwhile_is_rejected():
    acct = open_standard()
    acct.request_exit(1, ExitReason.EOD_SQUAREOFF)
    acct.positions.clear()  # stands in for the stop having closed it first
    (e,) = acct.on_bar("RELIANCE", bar(1, "1003.00", "1005.00", "1001.00", "1004.00"))
    assert (e.status, e.reject_reason, e.position_id) == ("REJECTED", "NO_POSITION", 1)


def test_equity_and_unrealized_pnl():
    acct = open_standard()
    fee = compute_fees(Side.BUY, Horizon.INTRADAY, ENTRY_TURNOVER).total
    assert acct.unrealized_paise() == 15_000
    assert acct.equity_paise() == CAPITAL + 15_000 - fee
    assert acct.equity_paise({"RELIANCE": D("1000.00")}) == CAPITAL - fee
    assert acct.equity_paise({"RELIANCE": D("1010.00")}) == CAPITAL + 50_000 - fee


def test_equity_identity_holds_after_a_partial_close():
    acct = open_standard()
    acct.request_exit(1, ExitReason.MANUAL_SQUAREOFF, quantity=20)
    acct.on_bar("RELIANCE", bar(1, "1003.00", "1005.00", "1001.00", "1004.00"))
    marks = {"RELIANCE": D("1004.00")}
    expected = (
        CAPITAL
        + acct.realized_net_pnl_paise
        + acct.unrealized_paise(marks)
        - acct.positions[1].entry_fees_paise
    )
    assert acct.unrealized_paise(marks) == 12_000  # 30 shares x INR 4
    assert acct.equity_paise(marks) == expected


def test_short_round_trip():
    acct = flat_account()
    acct.submit_entry(order(side=Side.SELL, stop="1010.00", target="990.00"))
    (entry,) = acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "998.00", "1002.00"))
    entry_fees = compute_fees(Side.SELL, Horizon.INTRADAY, ENTRY_TURNOVER)
    assert entry.fees == entry_fees
    assert acct.cash_paise == CAPITAL + ENTRY_TURNOVER - entry_fees.total  # sale proceeds in

    (e,) = acct.on_bar("RELIANCE", bar(1, "995.00", "996.00", "989.90", "990.50"))
    assert (e.side, e.exit_reason, e.fill_price) == (Side.BUY, ExitReason.TARGET_HIT, D("990.00"))
    assert e.trade.gross_pnl_paise == 50_000  # INR 500
    assert acct.cash_paise == CAPITAL + e.trade.net_pnl_paise
    assert not acct.positions


def test_swing_dp_charge_applies_once_per_scrip_per_ist_day():
    acct = flat_account()
    acct.submit_entry(order(stop="900.00", target="1100.00", horizon=Horizon.SWING))
    acct.on_bar("RELIANCE", bar(0, "1000.00", "1001.00", "999.00", "1000.00"))
    acct.request_exit(1, ExitReason.MANUAL_SQUAREOFF, quantity=20)
    acct.request_exit(1, ExitReason.MANUAL_SQUAREOFF, quantity=20)
    first, second = acct.on_bar("RELIANCE", bar(1, "1000.00", "1001.00", "999.00", "1000.00"))
    assert first.fees.dp == 2000
    assert second.fees.dp == 0

    acct.request_exit(1, ExitReason.TIME_STOP)  # the remaining 10, next day
    (third,) = acct.on_bar("RELIANCE", bar(24 * 60, "1000.00", "1001.00", "999.00", "1000.00"))
    assert third.fees.dp == 2000
    assert not acct.positions


def test_cancel_pending_entries():
    acct = flat_account()
    acct.submit_entry(order(limit="900.00"))
    acct.submit_entry(order(symbol="TCS", limit="900.00"))
    assert acct.cancel_pending_entries("TCS") == 1
    assert acct.pending_entry_count == 1
    assert acct.cancel_pending_entries() == 1
    assert acct.pending_entry_count == 0


def test_input_validation():
    with pytest.raises(ValueError):
        PaperAccount("default", 0)
    acct = open_standard()
    with pytest.raises(ValueError):
        acct.submit_entry(order(qty=0))
    with pytest.raises(ValueError):
        acct.submit_entry(order(limit="995.005"))
    with pytest.raises(KeyError):
        acct.request_exit(99, ExitReason.TIME_STOP)
    with pytest.raises(ValueError):
        acct.request_exit(1, ExitReason.TIME_STOP, quantity=51)


def roundtrip(acct: PaperAccount) -> PaperAccount:
    return PaperAccount.from_snapshot(json.loads(json.dumps(acct.snapshot())), fill_model=FLAT)


def busy_account() -> PaperAccount:
    """RELIANCE long with a queued exit, a part-sold TCS swing (DP charge used), a pending limit."""
    acct = flat_account()
    acct.submit_entry(order())
    acct.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    acct.submit_entry(
        order(qty=20, symbol="TCS", stop="900.00", target="1100.00", horizon=Horizon.SWING)
    )
    acct.on_bar("TCS", bar(0, "1000.00", "1001.00", "999.00", "1000.00"))
    acct.request_exit(2, ExitReason.MANUAL_SQUAREOFF, quantity=10)
    acct.on_bar("TCS", bar(1, "1000.00", "1001.00", "999.00", "1000.00"))
    acct.request_exit(1, ExitReason.EOD_SQUAREOFF)
    acct.submit_entry(order(symbol="INFY", limit="900.00", stop="890.00", target="910.00"))
    return acct


def test_snapshot_is_json_safe_and_round_trips():
    acct = busy_account()
    restored = roundtrip(acct)
    assert restored.snapshot() == acct.snapshot()
    assert restored.profile_id == acct.profile_id
    assert restored.cash_paise == acct.cash_paise
    assert restored.positions == acct.positions
    assert restored.pending_entry_count == 1
    assert restored.pending_exit_count == 1


def test_restored_account_behaves_like_the_original():
    original = busy_account()
    restored = roundtrip(original)
    later = [
        ("RELIANCE", bar(2, "1003.00", "1005.00", "1001.00", "1004.00")),
        ("TCS", bar(2, "1000.00", "1001.00", "999.00", "1000.00")),
        ("INFY", bar(2, "950.00", "951.00", "949.00", "950.00")),
    ]
    for symbol, b in later:
        assert restored.on_bar(symbol, b) == original.on_bar(symbol, b)
    assert restored.snapshot() == original.snapshot()


def test_dp_charge_memory_survives_a_restore():
    restored = roundtrip(busy_account())
    restored.request_exit(2, ExitReason.TIME_STOP)  # the other 10 TCS shares, same IST day
    (e,) = restored.on_bar("TCS", bar(3, "1000.00", "1001.00", "999.00", "1000.00"))
    assert e.fees.dp == 0


def test_settings_come_from_the_caller_on_restore():
    restored = PaperAccount.from_snapshot(flat_account().snapshot())  # default 5 bps
    restored.submit_entry(order())
    (e,) = restored.on_bar("RELIANCE", bar(0, "1000.00", "1004.00", "999.00", "1003.00"))
    assert e.fill_price == D("1000.50")


def test_unsupported_snapshot_version_is_rejected():
    snap = flat_account().snapshot()
    snap["version"] = 99
    with pytest.raises(ValueError):
        PaperAccount.from_snapshot(snap)


def test_update_stop_loss_tightening_only():
    acct = open_standard()
    pos = list(acct.positions.values())[0]
    assert pos.stop_loss == D("990.00")

    # Tighten BUY stop loss to 995.00 -> True
    assert acct.update_stop_loss(pos.id, D("995.00")) is True
    assert acct.positions[pos.id].stop_loss == D("995.00")
    # Loosen BUY stop loss back down to 992.00 -> False (rejected)
    assert acct.update_stop_loss(pos.id, D("992.00")) is False
    assert acct.positions[pos.id].stop_loss == D("995.00")
    # Non-existent position ID -> False
    assert acct.update_stop_loss(999, D("1000.00")) is False
