"""Autonomous 11 Risk Gates (RC-01 through RC-11) and Swing Eligibility.

Every gate is implemented as a pure function: zero SQLAlchemy, FastAPI, or wall-clock dependencies.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from app.market_clock import CLOSING, IST, OPEN
from app.paper.common import Horizon, Side, turnover_paise
from app.paper.fees import DEFAULT_FEE_SCHEDULE, FeeSchedule, compute_fees
from app.risk.models import (
    GateResult,
    GateStatus,
    MarketRiskState,
    PortfolioRiskContext,
    extract_trade_closed_at,
    extract_trade_pnl,
)
from app.risk.sectors import get_symbol_sector

if TYPE_CHECKING:
    from app.strategy.base import SignalCandidate

DEFAULT_ENTRY_START = time(9, 20)
DEFAULT_ENTRY_CUTOFF = time(15, 10)


# ---------------------------------------------------------------------------
# Gate RC-01: Per-Trade Risk Cap
# ---------------------------------------------------------------------------
def eval_rc01_per_trade_risk(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    config: Mapping[str, Any],
    entry_price: Decimal,
) -> tuple[GateResult, int, int]:
    """Evaluate stop distance, risk budget, and max allowed quantity by risk.

    Returns:
        (GateResult, stop_dist_paise, max_qty_by_risk)
    """
    per_trade_risk_pct = Decimal(str(config.get("risk.per_trade_risk_pct", "0.5")))
    # Hard cap 1.0% per Master Plan M8
    effective_risk_pct = min(per_trade_risk_pct, Decimal("1.0"))

    # Validate bracket direction relative to candidate side
    if candidate.side is Side.BUY:
        if candidate.stop_loss >= entry_price:
            return GateResult(
                gate_id="RC-01",
                name="Per-Trade Risk Cap",
                limit=f"{effective_risk_pct:.2f}% of equity",
                current="0.00%",
                status=GateStatus.BREACHED,
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
                passed=False,
                message=(
                    f"Invalid stop distance <= 0: BUY stop loss ₹{candidate.stop_loss:.2f} "
                    f">= entry ₹{entry_price:.2f}"
                ),
            ), 0, 0
        if candidate.target <= entry_price:
            return GateResult(
                gate_id="RC-01",
                name="Per-Trade Risk Cap",
                limit=f"{effective_risk_pct:.2f}% of equity",
                current="0.00%",
                status=GateStatus.BREACHED,
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
                passed=False,
                message=(
                    f"Invalid target: BUY target ₹{candidate.target:.2f} "
                    f"<= entry ₹{entry_price:.2f}"
                ),
            ), 0, 0
    elif candidate.side is Side.SELL:
        if candidate.stop_loss <= entry_price:
            return GateResult(
                gate_id="RC-01",
                name="Per-Trade Risk Cap",
                limit=f"{effective_risk_pct:.2f}% of equity",
                current="0.00%",
                status=GateStatus.BREACHED,
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
                passed=False,
                message=(
                    f"Invalid stop distance <= 0: SHORT stop loss ₹{candidate.stop_loss:.2f} "
                    f"<= entry ₹{entry_price:.2f}"
                ),
            ), 0, 0
        if candidate.target >= entry_price:
            return GateResult(
                gate_id="RC-01",
                name="Per-Trade Risk Cap",
                limit=f"{effective_risk_pct:.2f}% of equity",
                current="0.00%",
                status=GateStatus.BREACHED,
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
                passed=False,
                message=(
                    f"Invalid target: SHORT target ₹{candidate.target:.2f} "
                    f">= entry ₹{entry_price:.2f}"
                ),
            ), 0, 0

    stop_dist = abs(entry_price - candidate.stop_loss)
    stop_dist_paise = int(stop_dist * 100)

    if stop_dist_paise <= 0:
        res = GateResult(
            gate_id="RC-01",
            name="Per-Trade Risk Cap",
            limit=f"{effective_risk_pct:.2f}% of equity",
            current="0.00%",
            status=GateStatus.BREACHED,
            description="Stop distance × quantity max equity risk (hard cap 1.0%).",
            passed=False,
            message="Invalid stop distance <= 0",
        )
        return res, 0, 0

    equity = max(1, portfolio.equity_paise)
    risk_budget_paise = int(Decimal(equity) * effective_risk_pct / Decimal(100))
    max_qty = risk_budget_paise // stop_dist_paise

    if max_qty <= 0:
        budget_inr = risk_budget_paise / 100.0
        res = GateResult(
            gate_id="RC-01",
            name="Per-Trade Risk Cap",
            limit=f"{effective_risk_pct:.2f}% of equity",
            current=f"{effective_risk_pct:.2f}%+",
            status=GateStatus.BREACHED,
            description="Stop distance × quantity max equity risk (hard cap 1.0%).",
            passed=False,
            message=f"Single stop ₹{stop_dist:.2f} exceeds risk budget ₹{budget_inr:.2f}",
        )
        return res, stop_dist_paise, 0

    res = GateResult(
        gate_id="RC-01",
        name="Per-Trade Risk Cap",
        limit=f"{effective_risk_pct:.2f}% of equity",
        current=f"{(Decimal(stop_dist_paise * max_qty) / Decimal(equity) * 100):.2f}%",
        status=GateStatus.PASS,
        description="Stop distance × quantity max equity risk (hard cap 1.0%).",
        passed=True,
        message=f"Risk budget ₹{risk_budget_paise / 100:.2f} allows up to {max_qty} shares",
    )
    return res, stop_dist_paise, max_qty


# ---------------------------------------------------------------------------
# Gate RC-02: Max Single Position Size
# ---------------------------------------------------------------------------
def eval_rc02_position_size(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    config: Mapping[str, Any],
    entry_price: Decimal,
) -> tuple[GateResult, int]:
    """Evaluate max position size limit (default 10.0% of equity).

    Returns:
        (GateResult, max_qty_by_cap)
    """
    max_pos_pct = Decimal(str(config.get("risk.max_position_size_pct", "10.0")))
    equity = max(1, portfolio.equity_paise)
    max_pos_paise = int(Decimal(equity) * max_pos_pct / Decimal(100))

    share_price_paise = int(entry_price * 100)
    if share_price_paise <= 0:
        res = GateResult(
            gate_id="RC-02",
            name="Max Single Position Size",
            limit=f"{max_pos_pct:.2f}% of equity",
            current="0.00%",
            status=GateStatus.BREACHED,
            description="Maximum capital allocated to any single instrument position.",
            passed=False,
            message="Invalid share price <= 0",
        )
        return res, 0

    max_qty = max_pos_paise // share_price_paise
    if max_qty <= 0:
        cap_inr = max_pos_paise / 100.0
        res = GateResult(
            gate_id="RC-02",
            name="Max Single Position Size",
            limit=f"{max_pos_pct:.2f}% of equity",
            current=f"{((Decimal(share_price_paise) / Decimal(equity)) * 100):.2f}%",
            status=GateStatus.BREACHED,
            description="Maximum capital allocated to any single instrument position.",
            passed=False,
            message=f"Single share price ₹{entry_price:.2f} exceeds position cap ₹{cap_inr:.2f}",
        )
        return res, 0

    res = GateResult(
        gate_id="RC-02",
        name="Max Single Position Size",
        limit=f"{max_pos_pct:.2f}% of equity",
        current=f"{((Decimal(share_price_paise * max_qty) / Decimal(equity)) * 100):.2f}%",
        status=GateStatus.PASS,
        description="Maximum capital allocated to any single instrument position.",
        passed=True,
        message=f"Position cap ₹{max_pos_paise / 100:.2f} allows up to {max_qty} shares",
    )
    return res, max_qty


# ---------------------------------------------------------------------------
# Gate RC-03: Max Open Positions & Duplicate Check
# ---------------------------------------------------------------------------
def eval_rc03_max_open_positions(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate portfolio open position count and duplicate order/position rules."""
    symbol = candidate.symbol
    # 1. Existing position check
    for p in portfolio.positions.values():
        if p.symbol == symbol and p.horizon is candidate.horizon:
            return GateResult(
                gate_id="RC-03",
                name="Max Open Positions",
                limit=f"{config.get('risk.max_open_positions', 8)} positions",
                current=f"{len(portfolio.positions)} positions",
                status=GateStatus.BREACHED,
                description="Concurrent active portfolio trades cap.",
                passed=False,
                message=f"Position already open for {symbol} ({candidate.horizon.value})",
            )

    # 2. Queued pending order check
    for item in portfolio.pending_entries:
        order = getattr(item, "order", item)
        if getattr(order, "symbol", None) == symbol:
            return GateResult(
                gate_id="RC-03",
                name="Max Open Positions",
                limit=f"{config.get('risk.max_open_positions', 8)} positions",
                current=f"{len(portfolio.positions)} positions",
                status=GateStatus.BREACHED,
                description="Concurrent active portfolio trades cap.",
                passed=False,
                message=f"Pending entry order already queued for {symbol}",
            )

    # 3. Open count cap check
    max_positions = int(config.get("risk.max_open_positions", 8))
    active_count = len(portfolio.positions)
    if active_count >= max_positions:
        return GateResult(
            gate_id="RC-03",
            name="Max Open Positions",
            limit=f"{max_positions} positions",
            current=f"{active_count} positions",
            status=GateStatus.BREACHED,
            description="Concurrent active portfolio trades cap.",
            passed=False,
            message=f"Active positions ({active_count}) at portfolio cap ({max_positions})",
        )

    return GateResult(
        gate_id="RC-03",
        name="Max Open Positions",
        limit=f"{max_positions} positions",
        current=f"{active_count} positions",
        status=GateStatus.PASS,
        description="Concurrent active portfolio trades cap.",
        passed=True,
        message=f"Open positions {active_count} < cap {max_positions}",
    )


# ---------------------------------------------------------------------------
# Gate RC-04: Sector Allocation Limit
# ---------------------------------------------------------------------------
def eval_rc04_sector_allocation(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
    entry_price: Decimal,
    quantity: int,
) -> GateResult:
    """Evaluate aggregate sector exposure after candidate order fill (default 30.0% cap)."""
    sector_cap_pct = float(config.get("universe.sector_cap_pct", 30.0))
    equity = max(1, portfolio.equity_paise)
    max_sector_paise = int(equity * (sector_cap_pct / 100.0))

    target_sector = get_symbol_sector(candidate.symbol, market_state.sector_map)
    current_sector_val = 0

    for pos in portfolio.positions.values():
        if get_symbol_sector(pos.symbol, market_state.sector_map) == target_sector:
            current_sector_val += turnover_paise(pos.entry_price, pos.quantity)

    for item in portfolio.pending_entries:
        p_order = getattr(item, "order", item)
        p_sym = getattr(p_order, "symbol", None)
        if p_sym and get_symbol_sector(p_sym, market_state.sector_map) == target_sector:
            p_price = (
                getattr(p_order, "limit_price", None)
                or getattr(p_order, "stop_loss", Decimal("0"))
            )
            p_qty = getattr(p_order, "quantity", 0)
            current_sector_val += turnover_paise(p_price, p_qty)

    new_order_val = turnover_paise(entry_price, quantity)
    projected_val = current_sector_val + new_order_val
    projected_pct = (projected_val / equity) * 100.0

    if projected_val > max_sector_paise:
        return GateResult(
            gate_id="RC-04",
            name="Sector Allocation Limit",
            limit=f"{sector_cap_pct:.2f}% max per sector",
            current=f"{projected_pct:.2f}% ({target_sector})",
            status=GateStatus.BREACHED,
            description="Concentration limit across all stocks in any single sector.",
            passed=False,
            message=(
                f"Projected {target_sector} exposure ₹{projected_val / 100:.2f} "
                f"({projected_pct:.2f}%) exceeds {sector_cap_pct:.1f}% cap"
            ),
        )

    sec_msg = (
        f"{target_sector} exposure post-fill {projected_pct:.2f}% <= {sector_cap_pct:.1f}% limit"
    )
    return GateResult(
        gate_id="RC-04",
        name="Sector Allocation Limit",
        limit=f"{sector_cap_pct:.2f}% max per sector",
        current=f"{projected_pct:.2f}% ({target_sector})",
        status=GateStatus.PASS,
        description="Concentration limit across all stocks in any single sector.",
        passed=True,
        message=sec_msg,
    )


# ---------------------------------------------------------------------------
# Gate RC-05: Daily Loss Circuit Breaker
# ---------------------------------------------------------------------------
def eval_rc05_daily_loss(
    portfolio: PortfolioRiskContext,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate daily net loss vs start-of-day equity (default 2.0% circuit breaker)."""
    daily_loss_limit_pct = Decimal(str(config.get("risk.daily_loss_limit_pct", "2.0")))
    sod_equity = max(1, portfolio.start_of_day_equity_paise)
    max_loss_paise = int(Decimal(sod_equity) * daily_loss_limit_pct / Decimal(100))

    net_daily_pnl = portfolio.daily_realized_pnl_paise + portfolio.unrealized_pnl_paise
    daily_loss_paise = -net_daily_pnl if net_daily_pnl < 0 else 0
    daily_loss_pct = (Decimal(daily_loss_paise) / Decimal(sod_equity)) * 100

    if daily_loss_paise >= max_loss_paise:
        return GateResult(
            gate_id="RC-05",
            name="Daily Loss Circuit Breaker",
            limit=f"{daily_loss_limit_pct:.2f}% SOD equity",
            current=f"-{daily_loss_pct:.2f}%",
            status=GateStatus.BREACHED,
            description="Halt new trade entries for the remainder of the session.",
            passed=False,
            message=(
                f"Daily loss ₹{daily_loss_paise / 100:.2f} ({daily_loss_pct:.2f}%) "
                f"reached {daily_loss_limit_pct}% circuit breaker. New entries halted"
            ),
        )

    gain_pct = (abs(net_daily_pnl) / sod_equity) * 100
    current_label = f"+{gain_pct:.2f}%" if net_daily_pnl >= 0 else f"-{daily_loss_pct:.2f}%"
    return GateResult(
        gate_id="RC-05",
        name="Daily Loss Circuit Breaker",
        limit=f"{daily_loss_limit_pct:.2f}% SOD equity",
        current=current_label,
        status=GateStatus.PASS,
        description="Halt new trade entries for the remainder of the session.",
        passed=True,
        message=f"Daily PnL {current_label} within {daily_loss_limit_pct}% circuit breaker limit",
    )


# ---------------------------------------------------------------------------
# Gate RC-06: Max Peak Drawdown Breaker
# ---------------------------------------------------------------------------
def eval_rc06_peak_drawdown(
    portfolio: PortfolioRiskContext,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate peak-to-trough drawdown (default 8.0% halt until manual reset)."""
    max_dd_limit_pct = Decimal(str(config.get("risk.max_drawdown_limit_pct", "8.0")))
    peak_equity = max(1, portfolio.peak_equity_paise)
    current_equity = portfolio.equity_paise

    dd_paise = peak_equity - current_equity if current_equity < peak_equity else 0
    dd_pct = (Decimal(dd_paise) / Decimal(peak_equity)) * 100

    if dd_pct >= max_dd_limit_pct:
        return GateResult(
            gate_id="RC-06",
            name="Max Peak Drawdown Breaker",
            limit=f"{max_dd_limit_pct:.2f}% peak equity",
            current=f"{dd_pct:.2f}%",
            status=GateStatus.BREACHED,
            description="Peak equity circuit breaker: halt all bot trading until manual reset.",
            passed=False,
            message=(
                f"Peak drawdown ₹{dd_paise / 100:.2f} ({dd_pct:.2f}%) exceeds "
                f"{max_dd_limit_pct}% circuit breaker. Bot halted until manual reset"
            ),
        )

    return GateResult(
        gate_id="RC-06",
        name="Max Peak Drawdown Breaker",
        limit=f"{max_dd_limit_pct:.2f}% peak equity",
        current=f"{dd_pct:.2f}%",
        status=GateStatus.PASS,
        description="Peak equity circuit breaker: halt all bot trading until manual reset.",
        passed=True,
        message=f"Peak drawdown {dd_pct:.2f}% within {max_dd_limit_pct}% cap",
    )


# ---------------------------------------------------------------------------
# Gate RC-07: Quote Freshness Gate
# ---------------------------------------------------------------------------
def eval_rc07_quote_freshness(
    candidate: SignalCandidate,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate quote latency (default max 90 seconds)."""
    freshness_sec = float(config.get("risk.quote_freshness_sec", 90))
    quote_ts = market_state.quote_timestamps.get(candidate.symbol)

    if quote_ts is None:
        # Fallback to now if no quote_ts recorded in state
        return GateResult(
            gate_id="RC-07",
            name="Quote Freshness Gate",
            limit=f"< {int(freshness_sec)} seconds",
            current="Unknown",
            status=GateStatus.BREACHED,
            description="Block new entries if market quote data latency exceeds limit.",
            passed=False,
            message=f"Missing market quote timestamp for {candidate.symbol}",
        )

    latency = (market_state.now - quote_ts).total_seconds()
    if latency > freshness_sec:
        return GateResult(
            gate_id="RC-07",
            name="Quote Freshness Gate",
            limit=f"< {int(freshness_sec)} seconds",
            current=f"{int(latency)}s latency",
            status=GateStatus.BREACHED,
            description="Block new entries if market quote data latency exceeds limit.",
            passed=False,
            message=f"Market quote latency {int(latency)}s exceeds {int(freshness_sec)}s limit",
        )

    return GateResult(
        gate_id="RC-07",
        name="Quote Freshness Gate",
        limit=f"< {int(freshness_sec)} seconds",
        current=f"{int(latency)}s latency",
        status=GateStatus.PASS,
        description="Block new entries if market quote data latency exceeds limit.",
        passed=True,
        message=f"Market quote freshness {int(latency)}s < {int(freshness_sec)}s limit",
    )


# ---------------------------------------------------------------------------
# Gate RC-08: Session Timing Rules
# ---------------------------------------------------------------------------
def eval_rc08_session_timing(
    market_state: MarketRiskState,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate session rules: no entries in first 5m (09:15-09:20) or after square-off."""
    now_ist = market_state.now.astimezone(IST)
    current_time = now_ist.time()

    raw_sq = config.get("intraday.squareoff_time", "15:10")
    try:
        parts = str(raw_sq).strip().split(":")
        cutoff_time = time(int(parts[0]), int(parts[1]))
    except Exception:
        cutoff_time = DEFAULT_ENTRY_CUTOFF

    if not (OPEN <= current_time <= CLOSING):
        return GateResult(
            gate_id="RC-08",
            name="Session Timing Rules",
            limit="09:20 - 15:10 IST",
            current=f"Closed ({current_time.strftime('%H:%M')} IST)",
            status=GateStatus.BREACHED,
            description="No entries in first 5m / last 20m; mandatory square-off at 15:10 IST.",
            passed=False,
            message=f"Market session closed ({current_time.strftime('%H:%M')} IST)",
        )

    if current_time < DEFAULT_ENTRY_START:
        return GateResult(
            gate_id="RC-08",
            name="Session Timing Rules",
            limit="09:20 - 15:10 IST",
            current=f"Opening 5m ({current_time.strftime('%H:%M')} IST)",
            status=GateStatus.BREACHED,
            description="No entries in first 5m / last 20m; mandatory square-off at 15:10 IST.",
            passed=False,
            message="Entries blocked in opening 5m volatility window (09:15 - 09:20 IST)",
        )

    if current_time >= cutoff_time:
        return GateResult(
            gate_id="RC-08",
            name="Session Timing Rules",
            limit="09:20 - 15:10 IST",
            current=f"Square-off ({current_time.strftime('%H:%M')} IST)",
            status=GateStatus.BREACHED,
            description="No entries in first 5m / last 20m; mandatory square-off at 15:10 IST.",
            passed=False,
            message=f"Entries blocked after square-off cutoff {cutoff_time.strftime('%H:%M')} IST",
        )

    t_str = current_time.strftime("%H:%M")
    cut_str = cutoff_time.strftime("%H:%M")
    return GateResult(
        gate_id="RC-08",
        name="Session Timing Rules",
        limit="09:20 - 15:10 IST",
        current="Inside Active Window",
        status=GateStatus.PASS,
        description="No entries in first 5m / last 20m; mandatory square-off at 15:10 IST.",
        passed=True,
        message=f"Current time {t_str} IST inside active window (09:20 - {cut_str})",
    )


# ---------------------------------------------------------------------------
# Gate RC-09: Earnings Blackout Gate
# ---------------------------------------------------------------------------
def eval_rc09_earnings_blackout(
    candidate: SignalCandidate,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate pre-announcement earnings blackout window (T-1 before results)."""
    # Earnings-specific strategies own the trade and bypass blackout
    if candidate.strategy in ("earnings_event", "earnings_drift"):
        return GateResult(
            gate_id="RC-09",
            name="Earnings Blackout Gate",
            limit="T-1 before results",
            current="Bypassed (Earnings Strategy)",
            status=GateStatus.PASS,
            description="Pre-announcement blackout: block new discretionary trade entries.",
            passed=True,
            message="Earnings announcement owned by specialized earnings strategy",
        )

    blackout_days = int(config.get("universe.earnings_blackout_days", 1))
    now_date = market_state.now.astimezone(IST).date()
    cal = market_state.earnings_calendar or {}
    earnings_d = cal.get(candidate.symbol)
    if earnings_d is None and candidate.symbol == "TMPV":
        earnings_d = cal.get("TATAMOTORS")
    elif earnings_d is None and candidate.symbol == "TATAMOTORS":
        earnings_d = cal.get("TMPV")

    if earnings_d is not None:
        days_until = (earnings_d - now_date).days
        # T-1 window: results today (0) or tomorrow (1)
        if 0 <= days_until <= blackout_days:
            return GateResult(
                gate_id="RC-09",
                name="Earnings Blackout Gate",
                limit="T-1 before results",
                current=f"Blackout Active (Results {earnings_d.isoformat()})",
                status=GateStatus.BREACHED,
                description="Pre-announcement blackout: block new discretionary trade entries.",
                passed=False,
                message=f"{candidate.symbol} in T-{days_until} blackout (results on {earnings_d})",
            )

        # For SWING positions: check if earnings fall inside planned hold
        if candidate.horizon is Horizon.SWING:
            max_hold = int(config.get("swing.max_hold_days", 10))
            if 0 <= days_until <= max_hold:
                msg = (
                    f"{candidate.symbol} has results on {earnings_d} inside "
                    f"swing hold window ({max_hold} days)"
                )
                return GateResult(
                    gate_id="RC-09",
                    name="Earnings Blackout Gate",
                    limit="T-1 before results",
                    current=f"Swing Blackout (Results {earnings_d.isoformat()})",
                    status=GateStatus.BREACHED,
                    description="Pre-announcement blackout: block new discretionary trade entries.",
                    passed=False,
                    message=msg,
                )

    # Post-announcement negative earnings surprise blackout (WP-52)
    if candidate.side is Side.BUY:
        post_bo_days = int(config.get("universe.post_earnings_negative_blackout_days", 1))
        raw_esigs = market_state.earnings_signals or {}
        esigs = {k.upper(): v for k, v in raw_esigs.items()}
        sym = candidate.symbol.upper()
        esig = esigs.get(sym)
        if esig is None and sym == "TMPV":
            esig = esigs.get("TATAMOTORS")
        elif esig is None and sym == "TATAMOTORS":
            esig = esigs.get("TMPV")
        if esig is not None and post_bo_days >= 0:
            esig_dir = getattr(esig, "direction", "")
            esig_age = getattr(esig, "age_days", 999)
            esig_score = float(getattr(esig, "surprise_score", 0.0))
            if esig_dir == "BEARISH" and 0 <= esig_age <= post_bo_days:
                return GateResult(
                    gate_id="RC-09",
                    name="Earnings Blackout Gate",
                    limit="T-1 before results / post-earnings negative cool-off",
                    current=f"Negative Earnings Cool-off (T+{esig_age}d, score {esig_score:+.2f})",
                    status=GateStatus.BREACHED,
                    description=(
                        "Pre-announcement and post-earnings negative surprise blackout: "
                        "block new discretionary long entries."
                    ),
                    passed=False,
                    message=(
                        f"{candidate.symbol} in post-earnings negative surprise blackout "
                        f"(T+{esig_age}d, score {esig_score:+.2f})"
                    ),
                )

    return GateResult(
        gate_id="RC-09",
        name="Earnings Blackout Gate",
        limit="T-1 before results",
        current="Clean (No Blackouts)",
        status=GateStatus.PASS,
        description="Pre-announcement blackout: block new discretionary trade entries.",
        passed=True,
        message="No upcoming earnings release in blackout window",
    )


def _normalize_dt(dt: datetime) -> datetime:
    """Normalize datetime to UTC-aware datetime to prevent TypeError on subtraction."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


# ---------------------------------------------------------------------------
# Gate RC-10: News-Shock Breaker
# ---------------------------------------------------------------------------
def eval_rc10_news_shock(
    candidate: SignalCandidate,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
    portfolio: PortfolioRiskContext | None = None,
) -> GateResult:
    """Evaluate adverse high-materiality news shock in last 30 minutes (Section 6 M8)."""
    shock_window_sec = float(config.get("risk.news_shock_window_sec", 1800))  # 30 minutes
    min_materiality = float(config.get("risk.news_shock_min_materiality", 0.70))
    limit_str = f"Materiality >= {min_materiality:.2f}, window {int(shock_window_sec // 60)}m"

    if candidate.side is not Side.BUY:
        return GateResult(
            gate_id="RC-10",
            name="News-Shock Breaker",
            limit=limit_str,
            current="Armed & Clear",
            status=GateStatus.PASS,
            description="Negative LLM sentiment shock freezes entries on affected ticker for 30m.",
            passed=True,
            message="Shorts / Exits not blocked by news shock",
        )

    now_utc = _normalize_dt(market_state.now)

    for item in market_state.news_scores:
        if item.ticker.upper() == candidate.symbol.upper():
            item_ts = _normalize_dt(item.timestamp)
            age = (now_utc - item_ts).total_seconds()
            if -30.0 <= age <= shock_window_sec:
                is_high_mat = (
                    item.materiality.upper() == "HIGH"
                    or item.materiality_score >= min_materiality
                )
                is_negative = (
                    item.sentiment_label.upper() == "BEARISH"
                    or item.sentiment_score < 0.0
                )
                if is_high_mat and is_negative:
                    hl = getattr(item, "headline", "")
                    head_info = f": \"{hl[:60]}\"" if hl else ""
                    age_mins = max(0, int(age / 60))
                    msg = (
                        f"Adverse news on {candidate.symbol} {age_mins}m ago{head_info} "
                        f"(score {item.sentiment_score:+.2f}) freezes new longs"
                    )
                    return GateResult(
                        gate_id="RC-10",
                        name="News-Shock Breaker",
                        limit=limit_str,
                        current=f"Shock Active ({item.sentiment_score:+.2f})",
                        status=GateStatus.BREACHED,
                        description="Negative sentiment shock freezes ticker for 30m.",
                        passed=False,
                        message=msg,
                    )

    return GateResult(
        gate_id="RC-10",
        name="News-Shock Breaker",
        limit=limit_str,
        current="Armed & Clear",
        status=GateStatus.PASS,
        description="Negative LLM sentiment shock freezes entries on affected ticker for 30m.",
        passed=True,
        message=f"No adverse breaking news shock detected in {int(shock_window_sec // 60)}m window",
    )


# ---------------------------------------------------------------------------
# Gate RC-11: Strategy Cooldown Breaker
# ---------------------------------------------------------------------------
def eval_rc11_strategy_cooldown(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
) -> GateResult:
    """Evaluate consecutive losses cooldown (default 3 losses pauses strategy for 1 session)."""
    cooldown_losses = int(config.get("risk.strategy_cooldown_losses", 3))
    today_date = market_state.now.astimezone(IST).date()

    trades: list[Any] = []
    for t in portfolio.closed_trades:
        strat = t.get("strategy") if isinstance(t, Mapping) else getattr(t, "strategy", None)
        if strat != candidate.strategy:
            continue
        closed_at = extract_trade_closed_at(t)
        if closed_at is None or closed_at.astimezone(IST).date() != today_date:
            continue
        trades.append(t)

    trades.sort(key=lambda t: extract_trade_closed_at(t) or market_state.now)

    # Count consecutive losses from most recent closed trade backwards within today's session
    loss_streak = 0
    for trade in reversed(trades):
        pnl = extract_trade_pnl(trade)
        if pnl < 0:
            loss_streak += 1
        else:
            break

    if loss_streak >= cooldown_losses:
        return GateResult(
            gate_id="RC-11",
            name="Strategy Cooldown Breaker",
            limit=f"{cooldown_losses} consecutive losses",
            current=f"{loss_streak} consecutive losses",
            status=GateStatus.BREACHED,
            description="Pauses offending strategy engine for 1 trading session.",
            passed=False,
            message=(
                f"Strategy {candidate.strategy} paused after {loss_streak} consecutive losses "
                f"(limit {cooldown_losses})"
            ),
        )

    return GateResult(
        gate_id="RC-11",
        name="Strategy Cooldown Breaker",
        limit=f"{cooldown_losses} consecutive losses",
        current=f"{loss_streak} consecutive losses",
        status=GateStatus.PASS,
        description="Pauses offending strategy engine for 1 trading session.",
        passed=True,
        message=f"{loss_streak} consecutive losses < cooldown threshold {cooldown_losses}",
    )


# ---------------------------------------------------------------------------
# Swing Trading Eligibility Gate
# ---------------------------------------------------------------------------
def eval_swing_eligibility(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    market_state: MarketRiskState,
    config: Mapping[str, Any],
) -> GateResult | None:
    """Evaluate swing trading eligibility if candidate horizon is SWING."""
    if candidate.horizon is not Horizon.SWING:
        return None

    swing_enabled = bool(config.get("swing.enabled", False))
    if not swing_enabled:
        return GateResult(
            gate_id="SWING-01",
            name="Swing Engine Disabled",
            limit="swing.enabled = true",
            current="swing.enabled = false",
            status=GateStatus.BREACHED,
            description="Multi-day swing holding strategy disabled until intraday runs clean.",
            passed=False,
            message="Swing trading is disabled by configuration (swing.enabled=false)",
        )

    return GateResult(
        gate_id="SWING-01",
        name="Swing Engine Allowed",
        limit="swing.enabled = true",
        current="swing.enabled = true",
        status=GateStatus.PASS,
        description="Multi-day swing holding strategy.",
        passed=True,
        message="Swing trading enabled and verified",
    )


# ---------------------------------------------------------------------------
# Cash Sufficiency Check
# ---------------------------------------------------------------------------
def eval_cash_sufficiency(
    candidate: SignalCandidate,
    portfolio: PortfolioRiskContext,
    entry_price: Decimal,
    quantity: int,
    fee_schedule: FeeSchedule | None = None,
) -> tuple[GateResult, int]:
    """Ensure cash covers full trade turnover and fees (no unbacked margin)."""
    schedule = fee_schedule or DEFAULT_FEE_SCHEDULE
    qty = quantity

    if qty > 0:
        turnover = turnover_paise(entry_price, qty)
        fees = compute_fees(candidate.side, candidate.horizon, turnover, schedule=schedule)
        while qty > 0 and portfolio.cash_paise < turnover + fees.total:
            qty -= 1
            if qty > 0:
                turnover = turnover_paise(entry_price, qty)
                fees = compute_fees(candidate.side, candidate.horizon, turnover, schedule=schedule)

    if qty <= 0:
        cash_inr = portfolio.cash_paise / 100.0
        return (
            GateResult(
                gate_id="CASH-01",
                name="Cash Sufficiency",
                limit="Cash >= Turnover + Fees",
                current=f"₹{cash_inr:.2f} Available",
                status=GateStatus.BREACHED,
                description="Cash must cover 100% of order turnover plus fees.",
                passed=False,
                message=f"Cash ₹{cash_inr:.2f} insufficient for min lot of {candidate.symbol}",
            ),
            0,
        )

    return (
        GateResult(
            gate_id="CASH-01",
            name="Cash Sufficiency",
            limit="Cash >= Turnover + Fees",
            current=f"₹{portfolio.cash_paise / 100:.2f} Available",
            status=GateStatus.PASS,
            description="Cash must cover 100% of order turnover plus fees.",
            passed=True,
            message=f"Cash sufficient for {qty} shares of {candidate.symbol}",
        ),
        qty,
    )
