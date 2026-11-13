"""WP-22 fill model: market, limit, stop and bracket fills against one bar."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.paper.common import ExitReason, Side
from app.paper.fills import (
    Bar,
    FillModel,
    evaluate_bracket,
    fill_market,
    try_fill_limit,
    try_fill_stop,
)
from app.paper.slippage import SlippageModel

D = Decimal
TS = datetime(2026, 11, 12, 4, 0, tzinfo=UTC)
SLIPPY = FillModel()  # 5 bps, trade-through required
FLAT = FillModel(slippage=SlippageModel(bps=D("0")))  # isolates the trigger logic
TOUCH = FillModel(slippage=SlippageModel(bps=D("0")), limit_requires_trade_through=False)


def bar(o: str, h: str, low: str, c: str) -> Bar:
    return Bar(ts=TS, open=D(o), high=D(h), low=D(low), close=D(c), volume=1000)


def test_bar_rejects_naive_timestamp_and_bad_ohlc():
    with pytest.raises(ValueError):
        Bar(ts=datetime(2026, 11, 12, 4, 0), open=D("1"), high=D("2"), low=D("1"), close=D("1"))
    with pytest.raises(ValueError):
        bar("100", "99", "98", "99")  # high below open


def test_market_orders_fill_at_open_with_adverse_slippage():
    b = bar("1000.00", "1002.00", "998.00", "1001.00")
    buy = fill_market(Side.BUY, b, SLIPPY)
    sell = fill_market(Side.SELL, b, SLIPPY)
    assert (buy.price, buy.slippage_bps) == (D("1000.50"), D("5.00"))
    assert (sell.price, sell.slippage_bps) == (D("999.50"), D("5.00"))


def test_buy_limit_needs_trade_through():
    through = bar("1000.00", "1001.00", "994.90", "996.00")
    touch_only = bar("1000.00", "1001.00", "995.00", "996.00")
    assert try_fill_limit(Side.BUY, D("995.00"), through, SLIPPY).price == D("995.00")
    assert try_fill_limit(Side.BUY, D("995.00"), touch_only, SLIPPY) is None
    assert try_fill_limit(Side.BUY, D("995.00"), touch_only, TOUCH).price == D("995.00")


def test_limit_fills_carry_no_slippage():
    through = bar("1000.00", "1001.00", "994.90", "996.00")
    assert try_fill_limit(Side.BUY, D("995.00"), through, SLIPPY).slippage_bps == D("0.00")


def test_buy_limit_gap_down_fills_at_the_better_open():
    gap = bar("990.00", "992.00", "989.00", "991.00")
    assert try_fill_limit(Side.BUY, D("995.00"), gap, SLIPPY).price == D("990.00")


def test_sell_limit_mirror_cases():
    through = bar("1000.00", "1010.05", "999.00", "1005.00")
    touch_only = bar("1000.00", "1010.00", "999.00", "1005.00")
    gap = bar("1012.00", "1013.00", "1011.00", "1012.50")
    assert try_fill_limit(Side.SELL, D("1010.00"), through, SLIPPY).price == D("1010.00")
    assert try_fill_limit(Side.SELL, D("1010.00"), touch_only, SLIPPY) is None
    assert try_fill_limit(Side.SELL, D("1010.00"), gap, SLIPPY).price == D("1012.00")


def test_sell_stop_fills_at_trigger_with_slippage():
    b = bar("1000.00", "1001.00", "989.00", "991.00")
    slipped = try_fill_stop(Side.SELL, D("990.00"), b, SLIPPY)
    assert (slipped.price, slipped.slippage_bps) == (D("989.50"), D("5.05"))
    assert try_fill_stop(Side.SELL, D("990.00"), b, FLAT).price == D("990.00")


def test_sell_stop_gap_fills_at_the_open():
    gap = bar("980.00", "982.00", "978.00", "981.00")
    assert try_fill_stop(Side.SELL, D("990.00"), gap, FLAT).price == D("980.00")


def test_sell_stop_not_reached():
    b = bar("1000.00", "1001.00", "990.05", "995.00")
    assert try_fill_stop(Side.SELL, D("990.00"), b, SLIPPY) is None


def test_buy_stop_triggers_upward():
    b = bar("1000.00", "1011.00", "999.00", "1008.00")
    assert try_fill_stop(Side.BUY, D("1010.00"), b, FLAT).price == D("1010.00")
    assert try_fill_stop(Side.BUY, D("1010.00"), b, SLIPPY).price == D("1010.55")
    quiet = bar("1000.00", "1009.95", "999.00", "1008.00")
    assert try_fill_stop(Side.BUY, D("1010.00"), quiet, SLIPPY) is None


def test_long_bracket_target_only():
    b = bar("1000.00", "1011.00", "995.00", "1008.00")
    hit = evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.TARGET_HIT, D("1010.00"))


def test_long_bracket_stop_only():
    b = bar("1000.00", "1005.00", "988.00", "992.00")
    hit = evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.STOP_LOSS, D("990.00"))


def test_long_bracket_both_hit_in_one_bar_stop_wins():
    b = bar("1000.00", "1012.00", "988.00", "1005.00")
    hit = evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, FLAT)
    assert hit.reason is ExitReason.STOP_LOSS


def test_long_bracket_gap_up_through_target_wins_even_if_stop_also_in_range():
    b = bar("1015.00", "1016.00", "985.00", "1000.00")
    hit = evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.TARGET_HIT, D("1015.00"))


def test_long_bracket_gap_down_through_stop():
    b = bar("980.00", "983.00", "978.00", "981.00")
    hit = evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.STOP_LOSS, D("980.00"))


def test_short_bracket_both_hit_stop_wins():
    b = bar("1000.00", "1011.00", "989.00", "1000.00")
    hit = evaluate_bracket(Side.SELL, D("1010.00"), D("990.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.STOP_LOSS, D("1010.00"))


def test_short_bracket_target_only():
    b = bar("1000.00", "1004.00", "989.00", "992.00")
    hit = evaluate_bracket(Side.SELL, D("1010.00"), D("990.00"), b, FLAT)
    assert (hit.reason, hit.fill.price) == (ExitReason.TARGET_HIT, D("990.00"))


def test_bracket_quiet_bar_returns_none():
    b = bar("1000.00", "1005.00", "995.00", "1002.00")
    assert evaluate_bracket(Side.BUY, D("990.00"), D("1010.00"), b, SLIPPY) is None