"""Upstox equity charges for the NSE cash segment (intraday and delivery).

Rates verified 2026-11-11 at https://upstox.com/brokerage-charges/ (the old /chargeslist URL
redirects there). Each charge is rounded half-up to the paisa; GST is computed once on the sum of
the rounded taxable charges. Upstox's own contract-note rounding is not verified: reconcile
against the first real contract note (WP-94).
"""

from dataclasses import dataclass
from decimal import Decimal

from app.paper.common import Horizon, Side, round_half_up


@dataclass(frozen=True, slots=True)
class FeeSchedule:
    """Rates as Decimal fractions of turnover (0.001 is 0.1%); fixed charges in paise."""

    # Intraday: lower of this flat amount or brokerage_intraday_rate x turnover, per order.
    # Delivery: this flat amount per order.
    brokerage_per_order_paise: int = 2000
    brokerage_intraday_rate: Decimal = Decimal("0.001")
    stt_intraday_sell_rate: Decimal = Decimal("0.00025")  # sell side only
    stt_delivery_rate: Decimal = Decimal("0.001")  # buy and sell
    exchange_txn_rate: Decimal = Decimal("0.0000307")  # NSE, from 1 Mar 2026
    ipft_rate: Decimal = Decimal("0.000001")  # INR 10 per crore (page contradicts itself)
    sebi_rate: Decimal = Decimal("0.000001")  # INR 10 per crore
    stamp_intraday_buy_rate: Decimal = Decimal("0.00003")  # buy side only
    stamp_delivery_buy_rate: Decimal = Decimal("0.00015")  # buy side only
    dp_charge_paise: int = 2000  # delivery sells, once per scrip per day, GST applies
    gst_rate: Decimal = Decimal("0.18")


DEFAULT_FEE_SCHEDULE = FeeSchedule()


@dataclass(frozen=True, slots=True)
class FeeBreakdown:
    """Every charge on one executed order, in paise."""

    brokerage: int
    stt: int
    exchange: int
    ipft: int
    sebi: int
    stamp: int
    dp: int
    gst: int

    @property
    def total(self) -> int:
        return (
            self.brokerage
            + self.stt
            + self.exchange
            + self.ipft
            + self.sebi
            + self.stamp
            + self.dp
            + self.gst
        )


def compute_fees(
    side: Side,
    horizon: Horizon,
    turnover: int,
    *,
    dp_charge_due: bool = False,
    schedule: FeeSchedule = DEFAULT_FEE_SCHEDULE,
) -> FeeBreakdown:
    """Charges for one executed order of `turnover` paise.

    INTRADAY uses the intraday rates and SWING the delivery rates. `dp_charge_due` says this is
    the first delivery sell of the scrip today; the account tracks that, and it is ignored for
    intraday and for buys.
    """
    if turnover <= 0:
        raise ValueError("turnover must be positive")
    s = schedule
    t = Decimal(turnover)
    is_sell = side is Side.SELL
    is_intraday = horizon is Horizon.INTRADAY

    if is_intraday:
        brokerage = round_half_up(
            min(Decimal(s.brokerage_per_order_paise), t * s.brokerage_intraday_rate)
        )
        stt = round_half_up(t * s.stt_intraday_sell_rate) if is_sell else 0
        stamp = 0 if is_sell else round_half_up(t * s.stamp_intraday_buy_rate)
    else:
        brokerage = s.brokerage_per_order_paise
        stt = round_half_up(t * s.stt_delivery_rate)
        stamp = 0 if is_sell else round_half_up(t * s.stamp_delivery_buy_rate)

    exchange = round_half_up(t * s.exchange_txn_rate)
    ipft = round_half_up(t * s.ipft_rate)
    sebi = round_half_up(t * s.sebi_rate)
    dp = s.dp_charge_paise if (not is_intraday and is_sell and dp_charge_due) else 0
    gst = round_half_up(Decimal(brokerage + exchange + ipft + dp) * s.gst_rate)

    return FeeBreakdown(
        brokerage=brokerage,
        stt=stt,
        exchange=exchange,
        ipft=ipft,
        sebi=sebi,
        stamp=stamp,
        dp=dp,
        gst=gst,
    )