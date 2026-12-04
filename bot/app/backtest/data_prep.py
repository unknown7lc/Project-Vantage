"""WP-81: Historical backtest data preparation, corporate actions, survivorship & archive audit.

Pure-Python module (zero SQLAlchemy, FastAPI, network, or wall-clock dependencies).
Isolated from live `app.nse_holidays.HOLIDAYS` so worker/bot live holiday parity tests
remain untouched while backtests cover full 2022-2026 NSE equity market holidays.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from app.backtest.models import NSE_FEE_CHANGE_DATE
from app.market_clock import IST
from app.paper.common import TICK_SIZE
from app.paper.fills import Bar
from app.universe import NIFTY50

# Full 2022-2026 NSE Equity weekday holidays (YYYY-MM-DD -> holiday name).
# Kept separate from `app.nse_holidays.HOLIDAYS` (which mirrors the live CF Worker).
HISTORICAL_NSE_HOLIDAYS: dict[date, str] = {
    # 2022
    date(2022, 1, 26): "Republic Day",
    date(2022, 3, 1): "Mahashivratri",
    date(2022, 3, 18): "Holi",
    date(2022, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti / Mahavir Jayanti",
    date(2022, 4, 15): "Good Friday",
    date(2022, 5, 3): "Id-Ul-Fitr (Ramzan Id)",
    date(2022, 8, 9): "Muharram",
    date(2022, 8, 15): "Independence Day",
    date(2022, 8, 31): "Ganesh Chaturthi",
    date(2022, 10, 5): "Dussehra",
    date(2022, 10, 24): "Diwali Laxmi Pujan",
    date(2022, 10, 26): "Diwali Balipratipada",
    date(2022, 11, 8): "Gurunanak Jayanti",
    # 2023
    date(2023, 1, 26): "Republic Day",
    date(2023, 3, 7): "Holi",
    date(2023, 3, 30): "Ram Navami",
    date(2023, 4, 4): "Mahavir Jayanti",
    date(2023, 4, 7): "Good Friday",
    date(2023, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    date(2023, 5, 1): "Maharashtra Day",
    date(2023, 6, 29): "Bakri Id",
    date(2023, 8, 15): "Independence Day",
    date(2023, 9, 19): "Ganesh Chaturthi",
    date(2023, 10, 2): "Mahatma Gandhi Jayanti",
    date(2023, 10, 24): "Dussehra",
    date(2023, 11, 14): "Diwali Balipratipada",
    date(2023, 11, 27): "Gurunanak Jayanti",
    date(2023, 12, 25): "Christmas",
    # 2024
    date(2024, 1, 22): "Special Holiday (Ayodhya)",
    date(2024, 1, 26): "Republic Day",
    date(2024, 3, 8): "Mahashivratri",
    date(2024, 3, 25): "Holi",
    date(2024, 3, 29): "Good Friday",
    date(2024, 4, 11): "Id-Ul-Fitr (Ramzan Id)",
    date(2024, 4, 17): "Ram Navami",
    date(2024, 5, 1): "Maharashtra Day",
    date(2024, 5, 20): "Lok Sabha Election (Mumbai)",
    date(2024, 6, 17): "Bakri Id",
    date(2024, 7, 17): "Muharram",
    date(2024, 8, 15): "Independence Day",
    date(2024, 10, 2): "Mahatma Gandhi Jayanti",
    date(2024, 11, 1): "Diwali Laxmi Pujan",
    date(2024, 11, 15): "Gurunanak Jayanti",
    date(2024, 11, 20): "Maharashtra Assembly Election",
    date(2024, 12, 25): "Christmas",
    # 2025
    date(2025, 2, 26): "Mahashivratri",
    date(2025, 3, 14): "Holi",
    date(2025, 3, 31): "Id-Ul-Fitr (Ramzan Id)",
    date(2025, 4, 10): "Shri Mahavir Jayanti",
    date(2025, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    date(2025, 4, 18): "Good Friday",
    date(2025, 5, 1): "Maharashtra Day",
    date(2025, 8, 15): "Independence Day",
    date(2025, 8, 27): "Ganesh Chaturthi",
    date(2025, 10, 2): "Mahatma Gandhi Jayanti / Dussehra",
    date(2025, 10, 21): "Diwali Laxmi Pujan",
    date(2025, 10, 22): "Diwali Balipratipada",
    date(2025, 11, 5): "Prakash Gurpurb Sri Guru Nanak Dev",
    date(2025, 12, 25): "Christmas",
    # 2026
    date(2026, 1, 26): "Republic Day",
    date(2026, 3, 3): "Holi",
    date(2026, 3, 20): "Id-Ul-Fitr (Ramzan Id)",
    date(2026, 3, 26): "Shri Ram Navami",
    date(2026, 3, 31): "Shri Mahavir Jayanti",
    date(2026, 4, 3): "Good Friday",
    date(2026, 4, 14): "Dr. Baba Saheb Ambedkar Jayanti",
    date(2026, 5, 1): "Maharashtra Day",
    date(2026, 5, 27): "Bakri Id",
    date(2026, 6, 26): "Muharram",
    date(2026, 9, 14): "Ganesh Chaturthi",
    date(2026, 10, 2): "Mahatma Gandhi Jayanti",
    date(2026, 10, 20): "Dussehra",
    date(2026, 11, 10): "Diwali Balipratipada",
    date(2026, 11, 24): "Guru Nanak Jayanti",
    date(2026, 12, 25): "Christmas",
}


def is_historical_nse_holiday(d: date) -> bool:
    """Return True if `d` is an NSE equity weekday holiday in 2022-2026."""
    return d in HISTORICAL_NSE_HOLIDAYS


def is_historical_trading_day(d: date) -> bool:
    """Return True if `d` is a Monday-Friday non-holiday trading session."""
    return d.weekday() < 5 and d not in HISTORICAL_NSE_HOLIDAYS


def expected_trading_days(date_from: date, date_to: date) -> list[date]:
    """Return ordered NSE equity trading dates in `[date_from, date_to]`."""
    out: list[date] = []
    cur = date_from
    while cur <= date_to:
        if is_historical_trading_day(cur):
            out.append(cur)
        cur += timedelta(days=1)
    return out


@dataclass(frozen=True, slots=True)
class CorporateAction:
    """Historical corporate action adjusting bars strictly before `ex_date`."""

    symbol: str
    ex_date: date
    price_factor: Decimal
    volume_factor: Decimal = Decimal("1")
    kind: str = "DEMERGER"  # SPLIT | BONUS | DEMERGER
    note: str = ""


DEFAULT_CORPORATE_ACTIONS: tuple[CorporateAction, ...] = (
    CorporateAction(
        symbol="TMPV",
        ex_date=date(2025, 10, 14),
        price_factor=Decimal("0.5980"),
        volume_factor=Decimal("1"),
        kind="DEMERGER",
        note="Tata Motors CV/PV demerger; pre-2025-10-14 bars require demerger adjustment.",
    ),
)


def _snap_tick(price: Decimal) -> Decimal:
    """Round a Decimal price to the nearest NSE TICK_SIZE (0.05), floored at 0.05."""
    ticks = (price / TICK_SIZE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    snapped = ticks * TICK_SIZE
    return snapped if snapped >= TICK_SIZE else TICK_SIZE


def infer_demerger_factor(bars: Sequence[Bar], ex_date: date) -> Decimal | None:
    """Infer pre-ex-date demerger price multiplier from the last pre-ex close and first ex open.

    Returns `(first_ex_open / last_pre_close)` rounded to 4 decimals when an overnight
    step-down (< 0.90) is observed across `ex_date`, else None.
    """
    last_pre: Bar | None = None
    first_ex: Bar | None = None
    for bar in sorted(bars, key=lambda b: b.ts):
        bar_date = bar.ts.astimezone(IST).date()
        if bar_date < ex_date:
            last_pre = bar
        elif first_ex is None:
            first_ex = bar
            break

    if last_pre is None or first_ex is None or last_pre.close <= Decimal("0"):
        return None

    ratio = (first_ex.open / last_pre.close).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    if Decimal("0.05") <= ratio < Decimal("0.90"):
        return ratio
    return None


def _has_ex_date_boundary(bars: Sequence[Bar], ex_date: date) -> bool:
    """Return True if `bars` spans both before and on/after `ex_date`."""
    has_pre = False
    has_post = False
    for bar in bars:
        if bar.ts.astimezone(IST).date() < ex_date:
            has_pre = True
        else:
            has_post = True
        if has_pre and has_post:
            return True
    return False


def adjust_bars_for_corporate_actions(
    symbol: str,
    bars: Sequence[Bar],
    *,
    actions: Sequence[CorporateAction] | None = None,
    auto_infer_demerger: bool = False,
) -> list[Bar]:
    """Adjust historical OHLCV bars strictly before each matching corporate action `ex_date`.

    All adjusted OHLC prices are snapped to NSE `TICK_SIZE = Decimal("0.05")` and maintain
    the OHLC invariant `low <= min(open, close) <= max(open, close) <= high`.
    """
    sym = symbol.upper()
    source_actions = DEFAULT_CORPORATE_ACTIONS if actions is None else actions
    active_actions = sorted(
        [a for a in source_actions if a.symbol.upper() == sym],
        key=lambda a: a.ex_date,
    )
    if not active_actions or not bars:
        return list(bars)

    current = list(bars)
    for action in active_actions:
        factor = action.price_factor
        if auto_infer_demerger and action.kind == "DEMERGER":
            if _has_ex_date_boundary(current, action.ex_date):
                inferred = infer_demerger_factor(current, action.ex_date)
                if inferred is None:
                    # Boundary is present with no downward cliff: bars are already adjusted.
                    continue
                factor = inferred

        adjusted: list[Bar] = []
        for bar in current:
            bar_date = bar.ts.astimezone(IST).date()
            if bar_date >= action.ex_date:
                adjusted.append(bar)
                continue

            o = _snap_tick(bar.open * factor)
            h = _snap_tick(bar.high * factor)
            lo = _snap_tick(bar.low * factor)
            c = _snap_tick(bar.close * factor)
            high_fixed = max(h, o, c)
            low_fixed = min(lo, o, c)
            vol_fixed = max(0, round(float(Decimal(bar.volume) * action.volume_factor)))
            adjusted.append(
                Bar(
                    ts=bar.ts,
                    open=o,
                    high=high_fixed,
                    low=low_fixed,
                    close=c,
                    volume=vol_fixed,
                )
            )
        current = adjusted

    return current


@dataclass(frozen=True, slots=True)
class UniverseChange:
    """Semi-annual NIFTY 50 index reconstitution effective on `effective_date`."""

    effective_date: date
    added: tuple[str, ...]
    removed: tuple[str, ...]
    note: str = ""


# Chronological NIFTY 50 reconstitutions walking backwards from `app.universe.NIFTY50` (Nov 2026).
NIFTY50_REBALANCE_HISTORY: tuple[UniverseChange, ...] = (
    UniverseChange(
        effective_date=date(2024, 3, 28),
        added=("SHRIRAMFIN",),
        removed=("UPL",),
        note="March 2024 semi-annual NIFTY 50 rebalance",
    ),
    UniverseChange(
        effective_date=date(2024, 9, 30),
        added=("BEL", "TRENT"),
        removed=("DIVISLAB", "LTIM"),
        note="September 2024 semi-annual NIFTY 50 rebalance",
    ),
    UniverseChange(
        effective_date=date(2025, 3, 28),
        added=("ETERNAL", "JIOFIN"),
        removed=("BPCL", "BRITANNIA"),
        note="March 2025 semi-annual NIFTY 50 rebalance",
    ),
    UniverseChange(
        effective_date=date(2025, 9, 30),
        added=("INDIGO", "MAXHEALTH"),
        removed=("HEROMOTOCO", "INDUSINDBK"),
        note="September 2025 semi-annual NIFTY 50 rebalance",
    ),
    UniverseChange(
        effective_date=date(2026, 3, 27),
        added=("BSE",),
        removed=("WIPRO",),
        note="March 2026 semi-annual NIFTY 50 rebalance",
    ),
)


def nifty50_members_on(
    as_of: date,
    *,
    current_members: Iterable[str] | None = None,
    history: Sequence[UniverseChange] = NIFTY50_REBALANCE_HISTORY,
) -> frozenset[str]:
    """Return the point-in-time NIFTY 50 constituent set active on `as_of`."""
    members = {s.upper() for s in (NIFTY50.keys() if current_members is None else current_members)}
    for change in sorted(history, key=lambda c: c.effective_date, reverse=True):
        if change.effective_date > as_of:
            for sym in change.added:
                members.discard(sym.upper())
            for sym in change.removed:
                members.add(sym.upper())
    return frozenset(members)


def historical_nifty50_union(
    date_from: date,
    date_to: date,
    *,
    current_members: Iterable[str] | None = None,
    history: Sequence[UniverseChange] = NIFTY50_REBALANCE_HISTORY,
) -> frozenset[str]:
    """Return the union of NIFTY 50 constituents active in `[date_from, date_to]`."""
    probe_dates = [date_from, date_to] + [
        c.effective_date for c in history if date_from <= c.effective_date <= date_to
    ]
    union: set[str] = set()
    for d in probe_dates:
        union.update(nifty50_members_on(d, current_members=current_members, history=history))
    return frozenset(union)


@dataclass(frozen=True, slots=True)
class PriceCliff:
    """Large consecutive-session overnight move signaling an unadjusted split/demerger."""

    symbol: str
    prev_date: str
    next_date: str
    prev_close: str
    next_open: str
    pct_change: float


@dataclass(frozen=True, slots=True)
class ArchiveReadinessReport:
    """Summary of WP-24 Parquet archive completeness and corporate-action hygiene."""

    archive_dir: str
    date_from: str
    date_to: str
    interval: str
    expected_trading_days: int
    symbols_requested: int
    symbols_present: int
    missing_symbols: tuple[str, ...]
    symbol_coverage: dict[str, dict[str, Any]]
    price_cliffs: tuple[PriceCliff, ...]
    fee_regimes_crossed: tuple[str, ...]
    ready: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "archive_dir": self.archive_dir,
            "date_from": self.date_from,
            "date_to": self.date_to,
            "interval": self.interval,
            "expected_trading_days": self.expected_trading_days,
            "symbols_requested": self.symbols_requested,
            "symbols_present": self.symbols_present,
            "missing_symbols": list(self.missing_symbols),
            "symbol_coverage": self.symbol_coverage,
            "price_cliffs": [
                {
                    "symbol": c.symbol,
                    "prev_date": c.prev_date,
                    "next_date": c.next_date,
                    "prev_close": c.prev_close,
                    "next_open": c.next_open,
                    "pct_change": c.pct_change,
                }
                for c in self.price_cliffs
            ],
            "fee_regimes_crossed": list(self.fee_regimes_crossed),
            "ready": self.ready,
        }


def audit_archive_readiness(
    archive_dir: Path | str,
    date_from: date,
    date_to: date,
    *,
    symbols: Sequence[str] | None = None,
    interval: str = "1m",
    cliff_threshold_pct: float = 25.0,
    include_historical_members: bool = False,
) -> ArchiveReadinessReport:
    """Audit a WP-24 Parquet archive for missing symbols, missing sessions, and price cliffs."""
    from datetime import datetime, time

    from app.archive.storage import load_bars_parquet

    root = Path(archive_dir)
    if symbols is not None:
        target_symbols = sorted({s.upper() for s in symbols})
    elif include_historical_members:
        target_symbols = sorted(historical_nifty50_union(date_from, date_to))
    else:
        target_symbols = sorted(NIFTY50.keys())
    expected_days = expected_trading_days(date_from, date_to)
    expected_set = set(expected_days)

    from_dt = datetime.combine(date_from, time(0, 0), tzinfo=IST)
    to_dt = datetime.combine(date_to, time(23, 59, 59), tzinfo=IST)

    missing_symbols: list[str] = []
    coverage: dict[str, dict[str, Any]] = {}
    cliffs: list[PriceCliff] = []

    for sym in target_symbols:
        raw = load_bars_parquet(sym, interval, root, from_ts=from_dt, to_ts=to_dt)
        if not raw:
            missing_symbols.append(sym)
            continue

        by_day: dict[date, list[Bar]] = {}
        for hb in raw:
            b = hb.to_bar()
            d = b.ts.astimezone(IST).date()
            by_day.setdefault(d, []).append(b)

        days_present = sorted(by_day.keys())
        for d_key in days_present:
            by_day[d_key].sort(key=lambda bar_item: bar_item.ts)
        missing_days_count = len(expected_set - set(days_present))
        coverage[sym] = {
            "bars": len(raw),
            "trading_days_present": len(days_present),
            "missing_days_count": missing_days_count,
            "first_date": days_present[0].isoformat(),
            "last_date": days_present[-1].isoformat(),
        }

        for i in range(1, len(days_present)):
            prev_d = days_present[i - 1]
            next_d = days_present[i]
            prev_close = by_day[prev_d][-1].close
            next_open = by_day[next_d][0].open
            if prev_close > Decimal("0"):
                pct = float(((next_open - prev_close) / prev_close) * Decimal("100"))
                if abs(pct) >= cliff_threshold_pct:
                    cliffs.append(
                        PriceCliff(
                            symbol=sym,
                            prev_date=prev_d.isoformat(),
                            next_date=next_d.isoformat(),
                            prev_close=f"{prev_close:.2f}",
                            next_open=f"{next_open:.2f}",
                            pct_change=round(pct, 2),
                        )
                    )

    regimes: list[str] = []
    if date_from < NSE_FEE_CHANGE_DATE:
        regimes.append("pre_2026_03_01_0.00297pct")
    if date_to >= NSE_FEE_CHANGE_DATE:
        regimes.append("post_2026_03_01_0.00307pct")

    ready = (
        len(coverage) > 0
        and len(missing_symbols) == 0
        and len(cliffs) == 0
        and all(v["bars"] > 0 and v["missing_days_count"] == 0 for v in coverage.values())
    )

    return ArchiveReadinessReport(
        archive_dir=str(root),
        date_from=date_from.isoformat(),
        date_to=date_to.isoformat(),
        interval=interval,
        expected_trading_days=len(expected_days),
        symbols_requested=len(target_symbols),
        symbols_present=len(coverage),
        missing_symbols=tuple(missing_symbols),
        symbol_coverage=coverage,
        price_cliffs=tuple(cliffs),
        fee_regimes_crossed=tuple(regimes),
        ready=ready,
    )


def format_archive_audit_report(report: ArchiveReadinessReport) -> str:
    """Format an `ArchiveReadinessReport` as a concise CLI summary."""
    lines = [
        "PROJECT VANTAGE — WP-81 ARCHIVE READINESS AUDIT",
        "=" * 56,
        f"Archive Dir   : {report.archive_dir} ({report.interval})",
        (
            f"Date Window   : {report.date_from} -> {report.date_to} "
            f"({report.expected_trading_days} NSE days)"
        ),
        f"Symbols       : {report.symbols_present}/{report.symbols_requested} present",
        f"Fee Regimes   : {', '.join(report.fee_regimes_crossed) or 'N/A'}",
        f"Price Cliffs  : {len(report.price_cliffs)}",
        f"Ready         : {report.ready}",
    ]
    if report.missing_symbols:
        preview = ", ".join(report.missing_symbols[:10])
        suffix = "..." if len(report.missing_symbols) > 10 else ""
        lines.append(f"Missing ({len(report.missing_symbols)}): {preview}{suffix}")
    if report.price_cliffs:
        lines.append("Detected Overnight Price Cliffs:")
        for c in report.price_cliffs[:10]:
            lines.append(
                f"  - {c.symbol} {c.prev_date}->{c.next_date}: "
                f"{c.prev_close} -> {c.next_open} ({c.pct_change:+.2f}%)"
            )
    return "\n".join(lines)
