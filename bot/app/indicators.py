"""WP-21 item 3: indicators on completed 5-minute bars (EMA 9/21, RSI, ATR, VWAP, volume).

Pure and streaming: feed bars oldest first into an IndicatorCalculator and read the values after
each one. Live trading rebuilds it every tick from warm-up history plus today's bars, and the
backtest (WP-80) feeds two years through the same class, one step per bar, so both use one
code path. All maths is Decimal, like the bars.

Definitions (these are strategy inputs: change them only on purpose):
- EMA(n): seeded with the mean of the first n closes, then alpha = 2 / (n + 1).
- RSI(14): Wilder smoothing (seed = mean of the first 14 gains and losses). No losses gives 100,
  no moves at all gives 50.
- ATR(14): Wilder smoothing of the true range; the first bar's true range is high - low and
  later ones also use the previous close, so an overnight gap counts.
- EMA, RSI and ATR run continuously across days. VWAP restarts at each IST date: cumulative
  typical price (high + low + close) / 3 times volume, over cumulative volume.
- volume_avg: mean volume of the 20 bars BEFORE the latest one, so volume / volume_avg tells
  whether the latest bar is a spike.
- Nothing is returned until WARMUP_BARS bars have been fed: a Wilder average needs several
  times its period to forget its seed, and a signal on unconverged values is worse than none.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from app.market_clock import IST
from app.paper.fills import Bar

EMA_FAST = 9
EMA_SLOW = 21
RSI_PERIOD = 14
ATR_PERIOD = 14
VOLUME_PERIOD = 20
WARMUP_BARS = 100  # a little over one session of 5-minute bars (75)

ZERO = Decimal(0)
HUNDRED = Decimal(100)


@dataclass(frozen=True, slots=True)
class Indicators:
    """Indicator values as of the close of the 5-minute bar that opened at `ts`."""

    ts: datetime
    close: Decimal
    ema_fast: Decimal
    ema_slow: Decimal
    rsi: Decimal
    atr: Decimal
    vwap: Decimal | None  # None only while the day's cumulative volume is zero
    volume_avg: Decimal


class _Smoother:
    """Seeded with the mean of the first `period` values, then updated one value at a time."""

    def __init__(self, period: int) -> None:
        self.period = period
        self.value: Decimal | None = None
        self._seed: list[Decimal] = []

    def _step(self, value: Decimal, x: Decimal) -> Decimal:
        raise NotImplementedError

    def update(self, x: Decimal) -> Decimal | None:
        if self.value is None:
            self._seed.append(x)
            if len(self._seed) == self.period:
                self.value = sum(self._seed, ZERO) / self.period
        else:
            self.value = self._step(self.value, x)
        return self.value


class Ema(_Smoother):
    def __init__(self, period: int) -> None:
        super().__init__(period)
        self._alpha = Decimal(2) / (period + 1)

    def _step(self, value: Decimal, x: Decimal) -> Decimal:
        return value + self._alpha * (x - value)


class Wilder(_Smoother):
    def _step(self, value: Decimal, x: Decimal) -> Decimal:
        return (value * (self.period - 1) + x) / self.period


def _rsi(avg_gain: Decimal, avg_loss: Decimal) -> Decimal:
    if avg_loss == 0:
        return Decimal(50) if avg_gain == 0 else HUNDRED
    return HUNDRED - HUNDRED / (1 + avg_gain / avg_loss)


class IndicatorCalculator:
    def __init__(self) -> None:
        self._ema_fast = Ema(EMA_FAST)
        self._ema_slow = Ema(EMA_SLOW)
        self._gain = Wilder(RSI_PERIOD)
        self._loss = Wilder(RSI_PERIOD)
        self._atr = Wilder(ATR_PERIOD)
        self._volumes: deque[int] = deque(maxlen=VOLUME_PERIOD)
        self._last: Bar | None = None
        self._day: date | None = None
        self._cum_pv = ZERO
        self._cum_volume = 0
        self._count = 0

    def update(self, bar: Bar) -> Indicators | None:
        """Feed the next completed bar; None until WARMUP_BARS bars have been fed."""
        prev = self._last
        if prev is not None and bar.ts <= prev.ts:
            raise ValueError(f"bars must be fed oldest first: {bar.ts.isoformat()}")
        self._last = bar
        self._count += 1

        ema_fast = self._ema_fast.update(bar.close)
        ema_slow = self._ema_slow.update(bar.close)
        true_range = bar.high - bar.low
        if prev is not None:
            true_range = max(true_range, abs(bar.high - prev.close), abs(bar.low - prev.close))
            change = bar.close - prev.close
            self._gain.update(max(change, ZERO))
            self._loss.update(max(-change, ZERO))
        atr = self._atr.update(true_range)
        vwap = self._update_vwap(bar)
        volume_avg = None
        if len(self._volumes) == VOLUME_PERIOD:
            volume_avg = Decimal(sum(self._volumes)) / VOLUME_PERIOD
        self._volumes.append(bar.volume)

        avg_gain, avg_loss = self._gain.value, self._loss.value
        if (
            self._count < WARMUP_BARS
            or ema_fast is None
            or ema_slow is None
            or atr is None
            or avg_gain is None
            or avg_loss is None
            or volume_avg is None
        ):
            return None
        return Indicators(
            ts=bar.ts,
            close=bar.close,
            ema_fast=ema_fast,
            ema_slow=ema_slow,
            rsi=_rsi(avg_gain, avg_loss),
            atr=atr,
            vwap=vwap,
            volume_avg=volume_avg,
        )

    def _update_vwap(self, bar: Bar) -> Decimal | None:
        day = bar.ts.astimezone(IST).date()
        if day != self._day:
            self._day, self._cum_pv, self._cum_volume = day, ZERO, 0
        typical = (bar.high + bar.low + bar.close) / 3
        self._cum_pv += typical * bar.volume
        self._cum_volume += bar.volume
        return self._cum_pv / self._cum_volume if self._cum_volume else None


def latest_indicators(bars: Iterable[Bar]) -> Indicators | None:
    """Indicators at the last of `bars` (oldest first), or None if there is too little history."""
    calculator = IndicatorCalculator()
    result = None
    for bar in bars:
        result = calculator.update(bar)
    return result
