"""WP-22 fee calculator. Expected paise values are worked out by hand from the Upstox rate table."""

from decimal import Decimal

import pytest

from app.paper.common import Horizon, Side, turnover_paise
from app.paper.fees import FeeSchedule, compute_fees

LAKH = turnover_paise(Decimal("1000.00"), 100)  # INR 1,00,000 = 10,000,000 paise
QUARTER_LAKH = turnover_paise(Decimal("1000.00"), 25)  # INR 25,000


def test_turnover_is_exact_paise():
    assert LAKH == 10_000_000
    assert turnover_paise(Decimal("2500.05"), 3) == 750_015


def test_turnover_rejects_sub_paisa_price_and_bad_quantity():
    with pytest.raises(ValueError):
        turnover_paise(Decimal("100.005"), 1)
    with pytest.raises(ValueError):
        turnover_paise(Decimal("100.00"), 0)


def test_intraday_buy_one_lakh():
    f = compute_fees(Side.BUY, Horizon.INTRADAY, LAKH)
    assert f.brokerage == 2000  # 0.1% would be 10,000: the INR 20 cap binds
    assert f.stt == 0  # intraday STT is sell side only
    assert f.exchange == 307
    assert f.ipft == 10
    assert f.sebi == 10
    assert f.stamp == 300
    assert f.dp == 0
    assert f.gst == 417  # 18% of 2000 + 307 + 10 = 417.06
    assert f.total == 3044


def test_intraday_sell_one_lakh():
    f = compute_fees(Side.SELL, Horizon.INTRADAY, LAKH)
    assert (f.brokerage, f.stt, f.exchange, f.ipft, f.sebi) == (2000, 2500, 307, 10, 10)
    assert f.stamp == 0  # stamp duty is buy side only
    assert f.gst == 417
    assert f.total == 5244


def test_intraday_round_trip_one_lakh():
    buy = compute_fees(Side.BUY, Horizon.INTRADAY, LAKH)
    sell = compute_fees(Side.SELL, Horizon.INTRADAY, LAKH)
    assert buy.total + sell.total == 8288  # INR 82.88, about 0.083% of the capital


def test_intraday_brokerage_is_lower_of_flat_or_percent():
    ten_thousand = turnover_paise(Decimal("1000.00"), 10)  # INR 10,000
    f = compute_fees(Side.BUY, Horizon.INTRADAY, ten_thousand)
    assert f.brokerage == 1000  # 0.1% of INR 10,000 is INR 10, below the INR 20 cap


def test_small_profile_round_trip_quarter_lakh():
    buy = compute_fees(Side.BUY, Horizon.INTRADAY, QUARTER_LAKH)
    sell = compute_fees(Side.SELL, Horizon.INTRADAY, QUARTER_LAKH)
    assert buy.total == 2532
    assert sell.total == 3082
    assert buy.total + sell.total == 5614  # INR 56.14, about 0.22% of INR 25,000


def test_delivery_buy_one_lakh():
    f = compute_fees(Side.BUY, Horizon.SWING, LAKH)
    assert f.brokerage == 2000  # flat INR 20 per order
    assert f.stt == 10_000  # 0.1% on both sides
    assert f.stamp == 1500  # 0.015%
    assert f.dp == 0
    assert f.total == 14_244


def test_delivery_sell_with_and_without_dp_charge():
    without = compute_fees(Side.SELL, Horizon.SWING, LAKH)
    with_dp = compute_fees(Side.SELL, Horizon.SWING, LAKH, dp_charge_due=True)
    assert without.dp == 0
    assert without.total == 12_744
    assert with_dp.dp == 2000
    assert with_dp.gst == 777  # GST also applies to the DP charge: 18% of 4317
    assert with_dp.total == 15_104


def test_dp_charge_never_applies_to_intraday_or_buys():
    assert compute_fees(Side.SELL, Horizon.INTRADAY, LAKH, dp_charge_due=True).dp == 0
    assert compute_fees(Side.BUY, Horizon.SWING, LAKH, dp_charge_due=True).dp == 0


def test_halves_round_up():
    f = compute_fees(Side.BUY, Horizon.INTRADAY, QUARTER_LAKH)
    assert f.exchange == 77  # 76.75
    assert f.ipft == 3  # 2.5 rounds up


def test_total_is_sum_of_components():
    f = compute_fees(Side.SELL, Horizon.SWING, LAKH, dp_charge_due=True)
    parts = (f.brokerage, f.stt, f.exchange, f.ipft, f.sebi, f.stamp, f.dp, f.gst)
    assert f.total == sum(parts)


def test_schedule_is_overridable():
    pricey = FeeSchedule(exchange_txn_rate=Decimal("0.0001"))
    assert compute_fees(Side.BUY, Horizon.INTRADAY, LAKH, schedule=pricey).exchange == 1000


def test_non_positive_turnover_rejected():
    with pytest.raises(ValueError):
        compute_fees(Side.BUY, Horizon.INTRADAY, 0)