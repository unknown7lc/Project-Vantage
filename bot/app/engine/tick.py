"""WP-12 tick function: one pass of the paper engine for one scheduler tick.

Per tick and per active profile: restore the PaperAccount from its saved state, feed it every
completed 1-minute bar since its cursor, run the jobs (halt, square-off), let the strategy
queue entries on decision marks, then save once. Nothing here touches the database, the
network or the clock, so the same function runs in production, tests and the backtest.

Order inside a tick: bars first (earlier orders fill), then jobs, then new decisions. That
keeps the next-bar rule of D-023. Not built yet: TIME_STOP and MAX_HOLD (swing is off in v1).
"""

import logging
from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Self

from app.bars import settled_bars
from app.engine.ports import (
    AccountStore,
    BarSource,
    ProfileSpec,
    ProfileTickResult,
    RequestedExit,
    Strategy,
    SubmittedEntry,
)
from app.market_clock import CLOSING, IST, OPEN, in_tick_window, ist_midnight
from app.paper.account import PaperAccount
from app.paper.broker import PaperBroker
from app.paper.common import ExitReason, Horizon, Side
from app.paper.fees import FeeSchedule
from app.paper.fills import Bar, FillModel
from app.paper.slippage import SlippageModel
from app.risk.models import extract_trade_closed_at, extract_trade_pnl

log = logging.getLogger(__name__)

STATE_VERSION = 1
ONE_MINUTE = timedelta(minutes=1)
DEFAULT_SQUAREOFF = time(15, 10)
DEFAULT_SLIPPAGE_BPS = Decimal("5")
DECISION_TIMEFRAMES = ("1m", "5m")


def parse_squareoff(value: Any) -> time:
    """HH:MM IST from config. Anything unusable, or outside OPEN..CLOSING, becomes 15:10."""
    try:
        hh, mm = str(value).strip().split(":")
        parsed = time(int(hh), int(mm))
    except ValueError:
        log.warning("intraday.squareoff_time %r is not HH:MM; using %s", value, DEFAULT_SQUAREOFF)
        return DEFAULT_SQUAREOFF
    if not OPEN < parsed < CLOSING:
        log.warning("intraday.squareoff_time %s is outside %s-%s; using %s",
                    parsed, OPEN, CLOSING, DEFAULT_SQUAREOFF)
        return DEFAULT_SQUAREOFF
    return parsed


def _parse_slippage(value: Any) -> Decimal:
    try:
        bps = Decimal(str(value))
    except InvalidOperation:
        bps = Decimal("NaN")
    if not bps.is_finite() or bps < 0:
        log.warning("slippage bps %r is not a non-negative number; using %s",
                    value, DEFAULT_SLIPPAGE_BPS)
        return DEFAULT_SLIPPAGE_BPS
    return bps


@dataclass(frozen=True, slots=True)
class EngineSettings:
    squareoff_time: time = DEFAULT_SQUAREOFF
    slippage_bps: Decimal = DEFAULT_SLIPPAGE_BPS
    decision_timeframe: str = "5m"
    enforce_approval: bool = False
    fee_schedule: FeeSchedule | None = None

    @classmethod
    def from_config(
        cls,
        *,
        squareoff_time: Any = None,
        slippage_bps: Any = None,
        decision_timeframe: Any = None,
        enforce_approval: Any = False,
    ) -> Self:
        """Build from raw config values; bad values fall back to safe defaults with a warning."""
        timeframe = decision_timeframe
        if timeframe not in DECISION_TIMEFRAMES:
            log.warning("decision timeframe %r is not one of %s; using 5m",
                        timeframe, DECISION_TIMEFRAMES)
            timeframe = "5m"
        return cls(
            squareoff_time=parse_squareoff(squareoff_time),
            slippage_bps=_parse_slippage(slippage_bps),
            decision_timeframe=timeframe,
            enforce_approval=bool(enforce_approval),
        )


@dataclass(slots=True)
class TickResult:
    status: str  # OK | SKIPPED | FAILED
    reason: str | None = None
    profiles: list[ProfileTickResult] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)


def _wrap(account: PaperAccount, last_bar_ts: datetime | None) -> dict[str, Any]:
    return {
        "version": STATE_VERSION,
        "last_bar_ts": None if last_bar_ts is None else last_bar_ts.isoformat(),
        "account": account.snapshot(),
    }


def _unwrap(state: dict[str, Any]) -> tuple[dict[str, Any], datetime | None]:
    if state.get("version") != STATE_VERSION:
        raise ValueError(f"unsupported engine state version {state.get('version')!r}")
    raw = state["last_bar_ts"]
    return state["account"], None if raw is None else datetime.fromisoformat(raw)


def _load(
    spec: ProfileSpec,
    store: AccountStore,
    fill_model: FillModel,
    fee_schedule: FeeSchedule | None = None,
) -> tuple[PaperAccount, datetime | None]:
    raw = store.load(spec.id)
    if raw is None:
        account = PaperAccount(
            spec.id,
            spec.starting_capital_paise,
            fill_model=fill_model,
            fee_schedule=fee_schedule,
        )
        return account, None
    snapshot, cursor = _unwrap(raw)
    return (
        PaperAccount.from_snapshot(snapshot, fill_model=fill_model, fee_schedule=fee_schedule),
        cursor,
    )


def _after(cursor: datetime | None, now: datetime) -> datetime:
    return cursor if cursor is not None else ist_midnight(now)


def _cancel_pending_entries(account: PaperAccount, out: ProfileTickResult) -> None:
    pending = account.pending_entry_order_ids()
    if pending:
        account.cancel_pending_entries()
        out.cancelled_order_ids.extend(pending)


def _square_off(account: PaperAccount, now: datetime, out: ProfileTickResult) -> None:
    """Queue an exit for every intraday position that has none yet (safe to repeat).

    Per-position isolation: an error squaring off one position never aborts remaining positions.
    """
    for position in list(account.positions.values()):
        if position.horizon is not Horizon.INTRADAY or account.has_pending_exit(position.id):
            continue
        try:
            order_id = account.request_exit(position.id, ExitReason.EOD_SQUAREOFF)
            out.exit_requests.append(
                RequestedExit(
                    order_id,
                    position.id,
                    ExitReason.EOD_SQUAREOFF,
                    now,
                    symbol=position.symbol,
                    quantity=position.quantity,
                )
            )
        except Exception as exc:
            log.exception(
                "tick: square-off request failed for position %s (%s): %s",
                position.id,
                position.symbol,
                exc,
            )


def _is_decision_time(local: datetime, timeframe: str) -> bool:
    return timeframe == "1m" or local.minute % 5 == 0


def compute_session_pnl(account: PaperAccount, now: datetime) -> tuple[int, int]:
    """Compute (daily_realized_pnl_paise, start_of_day_equity_paise) for the session."""
    now_aware = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    today_date = now_aware.astimezone(IST).date()
    daily_realized = sum(
        extract_trade_pnl(t)
        for t in getattr(account, "closed_trades", ())
        if (
            extract_trade_closed_at(t) is not None
            and extract_trade_closed_at(t).astimezone(IST).date() == today_date
        )
    )
    total_equity = account.equity_paise()
    day_pnl = daily_realized + account.unrealized_paise()
    sod = total_equity - day_pnl
    sod_equity = sod if sod > 0 else account.starting_capital_paise
    return daily_realized, sod_equity


def _clean_stale_intraday_positions(
    account: PaperAccount, now: datetime, out: ProfileTickResult
) -> None:
    """Queue immediate EOD_SQUAREOFF for open INTRADAY positions opened before today (IST).

    Cleans up overnight or weekend carryovers before regular trading resumes.
    """
    now_aware = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    today_ist = now_aware.astimezone(IST).date()
    for position in list(account.positions.values()):
        if position.horizon is not Horizon.INTRADAY or account.has_pending_exit(position.id):
            continue
        opened_at = (
            position.opened_at
            if position.opened_at.tzinfo is not None
            else position.opened_at.replace(tzinfo=UTC)
        )
        if opened_at.astimezone(IST).date() < today_ist:
            try:
                order_id = account.request_exit(position.id, ExitReason.EOD_SQUAREOFF)
                out.exit_requests.append(
                    RequestedExit(
                        order_id,
                        position.id,
                        ExitReason.EOD_SQUAREOFF,
                        now_aware,
                        symbol=position.symbol,
                        quantity=position.quantity,
                    )
                )
                log.warning(
                    "tick: stale intraday position %s (%s, opened %s) queued for EOD_SQUAREOFF",
                    position.id,
                    position.symbol,
                    opened_at.astimezone(IST).date(),
                )
            except Exception as exc:
                log.exception(
                    "tick: stale intraday square-off failed for position %s (%s): %s",
                    position.id,
                    position.symbol,
                    exc,
                )


def _manage_open_positions(account: PaperAccount, now: datetime, out: ProfileTickResult) -> None:
    """Manage open intraday positions:
    1. Break-even stop: When gain >= +1.0R, tighten stop loss to entry price + TICK_SIZE.
    2. Profit lock: When gain >= +1.5R, trail stop loss to +0.75R.
    3. Stagnation exit (TIME_STOP): If held >= 90 mins with stagnant progress
       between -0.4R and +0.4R, exit.

    Per-position isolation: an error managing one position never aborts remaining positions.
    """
    tick_size = Decimal("0.05")
    for position in list(account.positions.values()):
        if position.horizon is not Horizon.INTRADAY or account.has_pending_exit(position.id):
            continue

        try:
            r_dist = abs(position.entry_price - position.initial_stop_loss)
            if r_dist <= Decimal("0"):
                continue

            current_mark = account._last_close.get(position.symbol)
            if current_mark is None:
                continue

            # 1 & 2. Trailing and break-even stop
            if position.side is Side.BUY:
                gain = current_mark - position.entry_price
                r_gain = gain / r_dist
                if r_gain >= Decimal("1.5"):
                    trail = position.entry_price + (Decimal("0.75") * r_dist)
                    account.update_stop_loss(position.id, trail.quantize(tick_size))
                elif r_gain >= Decimal("1.0") and position.stop_loss < position.entry_price:
                    be_stop = position.entry_price + tick_size
                    account.update_stop_loss(position.id, be_stop)
            elif position.side is Side.SELL:
                gain = position.entry_price - current_mark
                r_gain = gain / r_dist
                if r_gain >= Decimal("1.5"):
                    trail = position.entry_price - (Decimal("0.75") * r_dist)
                    account.update_stop_loss(position.id, trail.quantize(tick_size))
                elif r_gain >= Decimal("1.0") and position.stop_loss > position.entry_price:
                    be_stop = position.entry_price - tick_size
                    account.update_stop_loss(position.id, be_stop)

            # 3. Stagnation Time Stop (>= 90 mins holding with dead progress: -0.4R to +0.4R)
            holding_mins = (now - position.opened_at).total_seconds() / 60.0
            if holding_mins >= 90.0:
                if position.side is Side.BUY:
                    gain = current_mark - position.entry_price
                else:
                    gain = position.entry_price - current_mark
                r_gain = gain / r_dist
                if Decimal("-0.4") <= r_gain <= Decimal("0.4"):
                    order_id = account.request_exit(position.id, ExitReason.TIME_STOP)
                    out.exit_requests.append(
                        RequestedExit(
                            order_id,
                            position.id,
                            ExitReason.TIME_STOP,
                            now,
                            symbol=position.symbol,
                            quantity=position.quantity,
                        )
                    )
        except Exception as exc:
            log.exception(
                "tick: position management failed for position %s (%s): %s",
                position.id,
                position.symbol,
                exc,
            )


def _run_profile(
    spec: ProfileSpec,
    account: PaperAccount,
    cursor: datetime | None,
    fetched: Sequence[tuple[str, Bar]],
    now: datetime,
    settings: EngineSettings,
    halted: bool,
    strategy: Strategy | None,
    universe: frozenset[str] | None,
) -> tuple[ProfileTickResult, dict[str, Any]]:
    out = ProfileTickResult(spec.id)
    after = _after(cursor, now)
    due = sorted(
        ((s, b) for s, b in fetched if after < b.ts and b.ts + ONE_MINUTE <= now),
        key=lambda item: (item[1].ts, item[0]),
    )
    # Completeness guard (WP-21 item 2): never move the cursor past a minute that a symbol's
    # bar has not reached yet; the held-back bars are fetched again by the next tick.
    due, gaps = settled_bars(due, universe, now)
    for gap in gaps:
        log.warning("tick: profile %s accepts a bar gap at %s, missing %s",
                    spec.id, gap.ts.astimezone(IST).strftime("%H:%M"), ", ".join(gap.missing))
    last_bar_ts = cursor
    _clean_stale_intraday_positions(account, now, out)
    for symbol, bar in due:
        out.events.extend(account.on_bar(symbol, bar))
        last_bar_ts = bar.ts
    out.bars_processed = len(due)

    local = now.astimezone(IST)
    in_entry_hours = OPEN <= local.time() < settings.squareoff_time
    if local.time() >= settings.squareoff_time:
        _square_off(account, now, out)  # `>=`, not `==`: a late tick still squares off
    else:
        _manage_open_positions(account, now, out)
    if halted or not in_entry_hours:
        _cancel_pending_entries(account, out)  # halted, or square-off time reached
    elif strategy is not None and _is_decision_time(local, settings.decision_timeframe):
        broker = PaperBroker(account)
        daily_realized, sod_equity = compute_session_pnl(account, now)
        try:
            strategy_orders = strategy.decide(
                now,
                spec,
                account,
                due,
                daily_realized_pnl_paise=daily_realized,
                start_of_day_equity_paise=sod_equity,
            )
        except TypeError:
            strategy_orders = strategy.decide(now, spec, account, due)

        for order in strategy_orders:
            if order.approval is not None or settings.enforce_approval:
                order_id = broker.submit(order, now=now)
            else:
                order_id = account.submit_entry(order, now=now)
            out.submitted.append(SubmittedEntry(order_id, order, now))
        if hasattr(strategy, "drain_decisions"):
            out.decisions.extend(strategy.drain_decisions())
    return out, _wrap(account, last_bar_ts)


def run_tick(
    now: datetime,
    *,
    profiles: Sequence[ProfileSpec],
    settings: EngineSettings,
    halted: bool,
    bars: BarSource,
    store: AccountStore,
    strategy: Strategy | None = None,
    universe: Collection[str] | None = None,
) -> TickResult:
    if not in_tick_window(now):
        return TickResult("SKIPPED", "outside_tick_window")  # no store access at all

    expected = None if universe is None else frozenset(universe)

    fill_model = FillModel(slippage=SlippageModel(settings.slippage_bps))
    result = TickResult("OK")
    loaded: dict[str, tuple[PaperAccount, datetime | None]] = {}
    for spec in profiles:
        try:
            loaded[spec.id] = _load(spec, store, fill_model, fee_schedule=settings.fee_schedule)
        except Exception as exc:
            log.exception("tick: cannot load profile %s", spec.id)
            result.errors[spec.id] = f"load: {exc}"
    if loaded:
        floor = min(_after(cursor, now) for _, cursor in loaded.values())
        try:
            fetched = bars.bars_between(floor, now)
        except Exception as exc:
            log.exception("tick: bar fetch failed")
            return TickResult("FAILED", f"bar_fetch_failed: {exc}", errors=result.errors)
        if strategy is not None and hasattr(strategy, "update_bars") and fetched:
            strategy.update_bars(fetched)
        for spec in profiles:
            if spec.id not in loaded:
                continue
            account, cursor = loaded[spec.id]
            try:
                profile_result, state = _run_profile(
                    spec, account, cursor, fetched, now, settings, halted, strategy, expected
                )
                store.save(spec.id, state, profile_result)
                result.profiles.append(profile_result)
            except Exception as exc:
                log.exception("tick: profile %s failed", spec.id)
                result.errors[spec.id] = f"run: {exc}"
    if result.errors:
        result.status = "FAILED"
    return result