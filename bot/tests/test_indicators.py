from datetime import datetime, timedelta
from decimal import Decimal

import pytest

from app.indicators import WARMUP_BARS, Ema, IndicatorCalculator, Wilder, latest_indicators
from app.market_clock import IST
from app.paper.fills import Bar

FIVE = timedelta(minutes=5)
DAY1 = datetime(2026, 11, 17, 9, 15, tzinfo=IST)
DAY2 = datetime(2026, 11, 18, 9, 15, tzinfo=IST)


def make_bars(closes, *, start=DAY1, volume=10, spread=0):
    """Bars that open and close at the same price, with `spread` above and below."""
    bars = []
    for i, close in enumerate(closes):
        p = Decimal(close)
        bars.append(Bar(start + FIVE * i, p, p + spread, p - spread, p, volume))
    return bars


def test_ema_is_seeded_with_the_mean_then_smoothed():
    ema = Ema(3)
    assert [ema.update(Decimal(x)) for x in (1, 2)] == [None, None]
    assert ema.update(Decimal(3)) == 2  # mean of 1, 2, 3
    assert ema.update(Decimal(5)) == Decimal("3.5")  # alpha 0.5: 2 + 0.5 * (5 - 2)


def test_wilder_smoothing_is_seeded_with_the_mean_then_averaged():
    wilder = Wilder(3)
    assert [wilder.update(Decimal(x)) for x in (3, 3)] == [None, None]
    assert wilder.update(Decimal(6)) == 4
    assert wilder.update(Decimal(7)) == 5  # (4 * 2 + 7) / 3


def test_nothing_is_returned_before_the_warm_up_is_complete():
    bars = make_bars([100] * WARMUP_BARS)
    calculator = IndicatorCalculator()
    results = [calculator.update(bar) for bar in bars]
    assert all(r is None for r in results[:-1])
    assert results[-1] is not None
    assert latest_indicators(bars[:-1]) is None
    assert latest_indicators([]) is None


def test_a_flat_market():
    bars = make_bars([100] * WARMUP_BARS)
    result = latest_indicators(bars)
    assert result.ts == bars[-1].ts
    assert result.close == 100
    assert result.ema_fast == 100
    assert result.ema_slow == 100
    assert result.rsi == 50  # no moves at all
    assert result.atr == 0
    assert result.vwap == 100
    assert result.volume_avg == 10


def test_a_jump_on_the_last_bar():
    result = latest_indicators(make_bars([100] * (WARMUP_BARS - 1) + [110]))
    assert result.ema_fast == 102  # 100 + 2 / 10 * 10
    assert result.ema_slow == pytest.approx(Decimal("100.909090909"), abs=Decimal("1e-6"))
    assert result.rsi == 100  # gains and no losses


def test_rsi_of_a_steady_rise_and_a_steady_fall():
    rising = latest_indicators(make_bars(range(100, 100 + WARMUP_BARS)))
    falling = latest_indicators(make_bars(range(1000, 1000 - WARMUP_BARS, -1)))
    assert rising.rsi == 100
    assert falling.rsi == 0


def test_atr_of_a_constant_range():
    result = latest_indicators(make_bars([100] * WARMUP_BARS, spread=1))
    assert result.atr == 2  # high - low is 2 on every bar


def test_atr_counts_an_overnight_gap():
    day1 = make_bars([100] * (WARMUP_BARS - 1), spread=1)
    gap = make_bars([120], start=DAY2, spread=1)  # opens 20 above the previous close
    calculator = IndicatorCalculator()
    for bar in day1:
        calculator.update(bar)
    result = calculator.update(gap[0])
    # true range 21 (high 121 - previous close 100); (2 * 13 + 21) / 14 = 47 / 14
    assert result.atr == pytest.approx(Decimal(47) / 14, abs=Decimal("1e-9"))


def test_vwap_restarts_each_day():
    calculator = IndicatorCalculator()
    for bar in make_bars([100] * WARMUP_BARS):
        calculator.update(bar)
    first = calculator.update(make_bars([200], start=DAY2)[0])
    second = calculator.update(make_bars([100], start=DAY2 + FIVE)[0])
    assert first.vwap == 200  # yesterday's volume does not count
    assert second.vwap == 150  # (200 + 100) / 2 at equal volume


def test_vwap_is_none_while_the_days_volume_is_zero():
    result = latest_indicators(make_bars([100] * WARMUP_BARS, volume=0))
    assert result.vwap is None
    assert result.volume_avg == 0


def test_volume_average_excludes_the_latest_bar():
    bars = make_bars([100] * WARMUP_BARS)
    p = bars[-1].close
    bars[-1] = Bar(bars[-1].ts, p, p, p, p, 1000)  # a spike on the latest bar
    assert latest_indicators(bars).volume_avg == 10


def test_bars_must_be_fed_oldest_first():
    calculator = IndicatorCalculator()
    bar = make_bars([100])[0]
    calculator.update(bar)
    with pytest.raises(ValueError, match="oldest first"):
        calculator.update(bar)
