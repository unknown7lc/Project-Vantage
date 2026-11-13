"""WP-22 slippage model."""

from decimal import Decimal

import pytest

from app.paper.common import Side
from app.paper.slippage import (
    SlippageModel,
    adverse_price,
    ceil_to_tick,
    floor_to_tick,
    slippage_bps,
)

D = Decimal
DEFAULT = SlippageModel()  # 5 bps


def test_tick_snapping():
    assert ceil_to_tick(D("123.511725")) == D("123.55")
    assert floor_to_tick(D("123.388275")) == D("123.35")
    assert ceil_to_tick(D("100.05")) == D("100.05")
    assert floor_to_tick(D("100.05")) == D("100.05")


def test_default_is_five_bps():
    assert DEFAULT.bps == D("5")


def test_buy_pays_more_and_sell_receives_less():
    assert adverse_price(Side.BUY, D("1000.00"), DEFAULT) == D("1000.50")
    assert adverse_price(Side.SELL, D("1000.00"), DEFAULT) == D("999.50")
    assert adverse_price(Side.BUY, D("100.00"), DEFAULT) == D("100.05")
    assert adverse_price(Side.SELL, D("100.00"), DEFAULT) == D("99.95")


def test_result_is_snapped_against_the_trade():
    assert adverse_price(Side.BUY, D("123.45"), DEFAULT) == D("123.55")
    assert adverse_price(Side.SELL, D("123.45"), DEFAULT) == D("123.35")


def test_zero_bps_leaves_an_on_tick_price_unchanged():
    flat = SlippageModel(bps=D("0"))
    assert adverse_price(Side.BUY, D("250.35"), flat) == D("250.35")
    assert adverse_price(Side.SELL, D("250.35"), flat) == D("250.35")


def test_slippage_is_never_favourable():
    for ref in (D("17.65"), D("99.95"), D("1234.55"), D("45678.90")):
        assert adverse_price(Side.BUY, ref, DEFAULT) >= ref
        assert adverse_price(Side.SELL, ref, DEFAULT) <= ref


def test_realised_bps_is_reported_two_decimals():
    assert slippage_bps(Side.BUY, D("123.45"), D("123.55")) == D("8.10")
    assert slippage_bps(Side.SELL, D("123.45"), D("123.35")) == D("8.10")
    assert slippage_bps(Side.BUY, D("1000.00"), D("1000.50")) == D("5.00")


def test_invalid_inputs_rejected():
    with pytest.raises(ValueError):
        SlippageModel(bps=D("-1"))
    with pytest.raises(ValueError):
        adverse_price(Side.BUY, D("0"), DEFAULT)