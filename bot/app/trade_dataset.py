"""Read-only ML/analytics trade dataset builder and exporter (zero DB migrations).

Joins Neon Postgres ``trades``, ``orders``, ``decision_journal``, and ``candles_5m``
to produce point-in-time feature rows (zero lookahead), MAE/MFE trade-path excursions,
full order lifecycles, counterfactual decision logs, and segmented performance summaries.
"""

import csv
import json
from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.indicators import latest_indicators
from app.market_clock import IST
from app.models import Candle5m, DecisionJournal, Order, Trade
from app.paper.fills import Bar
from app.risk.sectors import get_symbol_sector

FIVE_MINUTES = timedelta(minutes=5)
DECISION_LOOKBACK = timedelta(minutes=15)
ORDER_MATCH_TOLERANCE = timedelta(minutes=2)

TRADE_COLUMNS: tuple[str, ...] = (
    "trade_id",
    "profile_id",
    "position_id",
    "symbol",
    "sector",
    "side",
    "strategy",
    "horizon",
    "mode",
    "quantity",
    "opened_at",
    "closed_at",
    "entry_date_ist",
    "entry_time_ist",
    "entry_hour_bucket",
    "entry_weekday",
    "holding_minutes",
    "entry_price",
    "exit_price",
    "gross_pnl_paise",
    "realized_pnl_paise",
    "fees_paise",
    "realized_pnl_pct",
    "r_multiple",
    "exit_reason",
    "is_win",
    "entry_order_type",
    "entry_slippage_bps",
    "exit_order_type",
    "exit_slippage_bps",
    "orders_for_position",
    "decision_id",
    "decision_confidence",
    "decision_risk_gate_result",
    "decision_reasoning",
    "mfe_paise",
    "mae_paise",
    "mfe_pct",
    "mae_pct",
    "excursion_bars_count",
    "entry_indicators_warmed_up",
    "entry_ema_fast",
    "entry_ema_slow",
    "entry_ema_spread_pct",
    "entry_rsi_14",
    "entry_atr_14",
    "entry_atr_pct",
    "entry_vwap",
    "entry_dist_from_vwap_pct",
    "entry_volume_ratio",
)

ORDER_COLUMNS: tuple[str, ...] = (
    "order_id",
    "profile_id",
    "position_id",
    "symbol",
    "sector",
    "side",
    "order_type",
    "quantity",
    "price",
    "trigger_price",
    "status",
    "strategy",
    "horizon",
    "mode",
    "placed_at",
    "filled_at",
    "filled_price",
    "slippage_bps",
    "fees_paise",
    "reject_reason",
)

DECISION_COLUMNS: tuple[str, ...] = (
    "decision_id",
    "ts",
    "date_ist",
    "time_ist",
    "hour_bucket",
    "profile_id",
    "symbol",
    "sector",
    "strategy",
    "action",
    "risk_gate_result",
    "confidence_score",
    "llm_reasoning",
)


def _aware_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _aware_candle_ist(dt: datetime) -> datetime:
    return dt.replace(tzinfo=IST) if dt.tzinfo is None else dt.astimezone(IST)


def _ist_hour_bucket(dt_ist: datetime) -> str:
    t = dt_ist.time()
    if time(9, 15) <= t < time(10, 0):
        return "09:15-10:00"
    if time(10, 0) <= t < time(11, 30):
        return "10:00-11:30"
    if time(11, 30) <= t < time(13, 30):
        return "11:30-13:30"
    if time(13, 30) <= t <= time(15, 30):
        return "13:30-15:30"
    return "OTHER"


def _in_ist_date_range(
    dt: datetime, since: date | None, until: date | None
) -> bool:
    d = _aware_utc(dt).astimezone(IST).date()
    if since is not None and d < since:
        return False
    if until is not None and d > until:
        return False
    return True


def _match_trade_orders(
    trade: Trade,
    by_position: dict[str, list[Order]],
    by_profile_symbol: dict[tuple[str, str], list[Order]],
) -> tuple[Order | None, Order | None, int]:
    """Resolve entry/exit Order rows for a closed trade cleanly across detached FKs."""
    pos_orders = by_position.get(trade.position_id, [])
    if pos_orders:
        entry = next((o for o in pos_orders if o.side == trade.side), None)
        exit_ord = next((o for o in pos_orders if o.side != trade.side), None)
        return entry, exit_ord, len(pos_orders)

    candidates = [
        o
        for o in by_profile_symbol.get((trade.profile_id, trade.symbol), ())
        if o.status == "FILLED"
    ]
    opened_utc = _aware_utc(trade.opened_at)
    closed_utc = _aware_utc(trade.closed_at)

    entry_best: Order | None = None
    entry_diff = ORDER_MATCH_TOLERANCE + timedelta(seconds=1)
    exit_best: Order | None = None
    exit_diff = ORDER_MATCH_TOLERANCE + timedelta(seconds=1)

    for ord_row in candidates:
        ts_ref = _aware_utc(ord_row.filled_at or ord_row.placed_at)
        if ord_row.side == trade.side:
            diff = abs(ts_ref - opened_utc)
            if diff <= ORDER_MATCH_TOLERANCE and diff < entry_diff:
                entry_best = ord_row
                entry_diff = diff
        else:
            diff = abs(ts_ref - closed_utc)
            if diff <= ORDER_MATCH_TOLERANCE and diff < exit_diff:
                exit_best = ord_row
                exit_diff = diff

    matched_count = int(entry_best is not None) + int(exit_best is not None)
    return entry_best, exit_best, matched_count


def _match_entry_decision(
    trade: Trade,
    decisions_by_profile_symbol: dict[tuple[str, str], list[DecisionJournal]],
) -> DecisionJournal | None:
    """Find latest point-in-time ENTER_LONG decision at or before entry (no lookahead)."""
    opened_utc = _aware_utc(trade.opened_at)
    candidates: list[DecisionJournal] = []
    for dec in decisions_by_profile_symbol.get((trade.profile_id, trade.symbol), ()):
        if dec.action != "ENTER_LONG":
            continue
        dec_ts = _aware_utc(dec.ts)
        delta = opened_utc - dec_ts
        if timedelta(0) <= delta <= DECISION_LOOKBACK:
            candidates.append(dec)

    if not candidates:
        return None
    # Prefer matching strategy name, then closest decision prior to entry
    candidates.sort(
        key=lambda d: (d.strategy == trade.strategy, _aware_utc(d.ts)),
        reverse=True,
    )
    return candidates[0]


def _compute_excursions(
    trade: Trade,
    bars: Sequence[Bar],
) -> tuple[int, int, float, float, int]:
    """Compute MFE and MAE over 5m bars overlapping [opened_at, closed_at]."""
    opened_utc = _aware_utc(trade.opened_at)
    closed_utc = _aware_utc(trade.closed_at)
    trade_bars = [
        b
        for b in bars
        if (b.ts.astimezone(UTC) + FIVE_MINUTES) > opened_utc
        and b.ts.astimezone(UTC) <= closed_utc
    ]

    max_high = max([trade.entry_price, trade.exit_price, *(b.high for b in trade_bars)])
    min_low = min([trade.entry_price, trade.exit_price, *(b.low for b in trade_bars)])

    if trade.side == "BUY":
        mfe_diff = max_high - trade.entry_price
        mae_diff = min_low - trade.entry_price
    else:
        mfe_diff = trade.entry_price - min_low
        mae_diff = trade.entry_price - max_high

    mfe_paise = int(mfe_diff * trade.quantity * 100)
    mae_paise = int(mae_diff * trade.quantity * 100)
    if trade.entry_price > Decimal("0"):
        mfe_pct = round(float(mfe_diff / trade.entry_price * 100), 4)
        mae_pct = round(float(mae_diff / trade.entry_price * 100), 4)
    else:
        mfe_pct = 0.0
        mae_pct = 0.0
    return mfe_paise, mae_paise, mfe_pct, mae_pct, len(trade_bars)


def _compute_entry_indicators(
    opened_at: datetime,
    bars: Sequence[Bar],
) -> dict[str, Any]:
    """Compute point-in-time IndicatorCalculator features strictly completed <= opened_at."""
    opened_utc = _aware_utc(opened_at)
    prior_bars = [b for b in bars if (b.ts.astimezone(UTC) + FIVE_MINUTES) <= opened_utc]
    ind = latest_indicators(prior_bars) if prior_bars else None

    if ind is None:
        return {
            "entry_indicators_warmed_up": False,
            "entry_ema_fast": None,
            "entry_ema_slow": None,
            "entry_ema_spread_pct": None,
            "entry_rsi_14": None,
            "entry_atr_14": None,
            "entry_atr_pct": None,
            "entry_vwap": None,
            "entry_dist_from_vwap_pct": None,
            "entry_volume_ratio": None,
        }

    ema_spread_pct = (
        round(float((ind.ema_fast - ind.ema_slow) / ind.ema_slow * 100), 4)
        if ind.ema_slow > Decimal("0")
        else None
    )
    atr_pct = (
        round(float(ind.atr / ind.close * 100), 4) if ind.close > Decimal("0") else None
    )
    dist_vwap_pct = (
        round(float((ind.close - ind.vwap) / ind.vwap * 100), 4)
        if ind.vwap is not None and ind.vwap > Decimal("0")
        else None
    )
    last_vol = prior_bars[-1].volume
    vol_ratio = (
        round(float(Decimal(last_vol) / ind.volume_avg), 4)
        if ind.volume_avg > Decimal("0")
        else None
    )
    return {
        "entry_indicators_warmed_up": True,
        "entry_ema_fast": f"{ind.ema_fast:.2f}",
        "entry_ema_slow": f"{ind.ema_slow:.2f}",
        "entry_ema_spread_pct": ema_spread_pct,
        "entry_rsi_14": round(float(ind.rsi), 2),
        "entry_atr_14": f"{ind.atr:.2f}",
        "entry_atr_pct": atr_pct,
        "entry_vwap": f"{ind.vwap:.2f}" if ind.vwap is not None else None,
        "entry_dist_from_vwap_pct": dist_vwap_pct,
        "entry_volume_ratio": vol_ratio,
    }


def build_trades_dataset(
    session: Session,
    *,
    profile_id: str | None = None,
    since: date | None = None,
    until: date | None = None,
) -> list[dict[str, Any]]:
    """Return enriched closed-trade feature rows ready for CSV/Parquet analytics."""
    q = select(Trade).order_by(Trade.closed_at.asc(), Trade.id.asc())
    if profile_id is not None:
        q = q.where(Trade.profile_id == profile_id)
    trades = [
        t
        for t in session.scalars(q)
        if _in_ist_date_range(t.closed_at, since, until)
    ]
    if not trades:
        return []

    symbols = sorted({t.symbol for t in trades})
    max_closed_ist = max(_aware_utc(t.closed_at).astimezone(IST) for t in trades)

    # Batch-load related Orders
    oq = select(Order).where(Order.symbol.in_(symbols))
    if profile_id is not None:
        oq = oq.where(Order.profile_id == profile_id)
    orders_by_pos: dict[str, list[Order]] = defaultdict(list)
    orders_by_ps: dict[tuple[str, str], list[Order]] = defaultdict(list)
    for ord_row in session.scalars(oq):
        if ord_row.position_id is not None:
            orders_by_pos[ord_row.position_id].append(ord_row)
        orders_by_ps[(ord_row.profile_id, ord_row.symbol)].append(ord_row)

    # Batch-load DecisionJournal records
    dq = select(DecisionJournal).where(DecisionJournal.symbol.in_(symbols))
    if profile_id is not None:
        dq = dq.where(DecisionJournal.profile_id == profile_id)
    decisions_by_ps: dict[tuple[str, str], list[DecisionJournal]] = defaultdict(list)
    for dec in session.scalars(dq):
        decisions_by_ps[(dec.profile_id, dec.symbol)].append(dec)

    # Batch-load Candle5m bars up to max_closed_ist, sorted oldest first per symbol
    cq = (
        select(Candle5m)
        .where(Candle5m.symbol.in_(symbols), Candle5m.ts <= max_closed_ist)
        .order_by(Candle5m.ts.asc())
    )
    bars_by_symbol: dict[str, list[Bar]] = defaultdict(list)
    for row in session.scalars(cq):
        bar_ts_ist = _aware_candle_ist(row.ts)
        if bar_ts_ist <= max_closed_ist:
            bars_by_symbol[row.symbol].append(
                Bar(
                    ts=bar_ts_ist,
                    open=row.open,
                    high=row.high,
                    low=row.low,
                    close=row.close,
                    volume=row.volume,
                )
            )

    records: list[dict[str, Any]] = []
    for trade in trades:
        opened_utc = _aware_utc(trade.opened_at)
        closed_utc = _aware_utc(trade.closed_at)
        opened_ist = opened_utc.astimezone(IST)
        holding_minutes = round((closed_utc - opened_utc).total_seconds() / 60.0, 2)

        notional_paise = float(trade.entry_price * trade.quantity * 100)
        realized_pnl_pct = (
            round((trade.realized_pnl_paise / notional_paise) * 100.0, 4)
            if notional_paise > 0
            else 0.0
        )

        entry_ord, exit_ord, pos_order_count = _match_trade_orders(
            trade, orders_by_pos, orders_by_ps
        )
        decision = _match_entry_decision(trade, decisions_by_ps)
        sym_bars = bars_by_symbol.get(trade.symbol, ())
        mfe_paise, mae_paise, mfe_pct, mae_pct, exc_bars = _compute_excursions(
            trade, sym_bars
        )
        ind_feats = _compute_entry_indicators(opened_utc, sym_bars)

        records.append(
            {
                "trade_id": trade.id,
                "profile_id": trade.profile_id,
                "position_id": trade.position_id,
                "symbol": trade.symbol,
                "sector": get_symbol_sector(trade.symbol),
                "side": trade.side,
                "strategy": trade.strategy,
                "horizon": trade.horizon,
                "mode": trade.mode,
                "quantity": trade.quantity,
                "opened_at": opened_utc.isoformat(),
                "closed_at": closed_utc.isoformat(),
                "entry_date_ist": opened_ist.date().isoformat(),
                "entry_time_ist": opened_ist.strftime("%H:%M:%S"),
                "entry_hour_bucket": _ist_hour_bucket(opened_ist),
                "entry_weekday": opened_ist.strftime("%a"),
                "holding_minutes": holding_minutes,
                "entry_price": f"{trade.entry_price:.2f}",
                "exit_price": f"{trade.exit_price:.2f}",
                "gross_pnl_paise": trade.realized_pnl_paise + trade.fees_paise,
                "realized_pnl_paise": trade.realized_pnl_paise,
                "fees_paise": trade.fees_paise,
                "realized_pnl_pct": realized_pnl_pct,
                "r_multiple": float(trade.r_multiple),
                "exit_reason": trade.exit_reason,
                "is_win": 1 if trade.realized_pnl_paise > 0 else 0,
                "entry_order_type": entry_ord.order_type if entry_ord is not None else None,
                "entry_slippage_bps": (
                    float(entry_ord.slippage_bps)
                    if entry_ord is not None and entry_ord.slippage_bps is not None
                    else None
                ),
                "exit_order_type": exit_ord.order_type if exit_ord is not None else None,
                "exit_slippage_bps": (
                    float(exit_ord.slippage_bps)
                    if exit_ord is not None and exit_ord.slippage_bps is not None
                    else None
                ),
                "orders_for_position": pos_order_count,
                "decision_id": decision.id if decision is not None else None,
                "decision_confidence": (
                    float(decision.confidence_score) if decision is not None else None
                ),
                "decision_risk_gate_result": (
                    decision.risk_gate_result if decision is not None else None
                ),
                "decision_reasoning": (
                    decision.llm_reasoning if decision is not None else None
                ),
                "mfe_paise": mfe_paise,
                "mae_paise": mae_paise,
                "mfe_pct": mfe_pct,
                "mae_pct": mae_pct,
                "excursion_bars_count": exc_bars,
                **ind_feats,
            }
        )
    return records


def build_orders_dataset(
    session: Session,
    *,
    profile_id: str | None = None,
    since: date | None = None,
    until: date | None = None,
) -> list[dict[str, Any]]:
    """Return full order lifecycle rows (PENDING, FILLED, CANCELLED, REJECTED)."""
    q = select(Order).order_by(Order.placed_at.asc(), Order.id.asc())
    if profile_id is not None:
        q = q.where(Order.profile_id == profile_id)

    rows: list[dict[str, Any]] = []
    for o in session.scalars(q):
        if not _in_ist_date_range(o.placed_at, since, until):
            continue
        rows.append(
            {
                "order_id": o.id,
                "profile_id": o.profile_id,
                "position_id": o.position_id,
                "symbol": o.symbol,
                "sector": get_symbol_sector(o.symbol),
                "side": o.side,
                "order_type": o.order_type,
                "quantity": o.quantity,
                "price": f"{o.price:.2f}",
                "trigger_price": (
                    f"{o.trigger_price:.2f}" if o.trigger_price is not None else None
                ),
                "status": o.status,
                "strategy": o.strategy,
                "horizon": o.horizon,
                "mode": o.mode,
                "placed_at": _aware_utc(o.placed_at).isoformat(),
                "filled_at": _aware_utc(o.filled_at).isoformat() if o.filled_at else None,
                "filled_price": (
                    f"{o.filled_price:.2f}" if o.filled_price is not None else None
                ),
                "slippage_bps": (
                    float(o.slippage_bps) if o.slippage_bps is not None else None
                ),
                "fees_paise": o.fees_paise,
                "reject_reason": o.reject_reason,
            }
        )
    return rows


def build_decisions_dataset(
    session: Session,
    *,
    profile_id: str | None = None,
    since: date | None = None,
    until: date | None = None,
) -> list[dict[str, Any]]:
    """Return all autonomous decision journal records including skipped/blocked entries."""
    q = select(DecisionJournal).order_by(
        DecisionJournal.ts.asc(), DecisionJournal.id.asc()
    )
    if profile_id is not None:
        q = q.where(DecisionJournal.profile_id == profile_id)

    rows: list[dict[str, Any]] = []
    for d in session.scalars(q):
        if not _in_ist_date_range(d.ts, since, until):
            continue
        ts_utc = _aware_utc(d.ts)
        ts_ist = ts_utc.astimezone(IST)
        rows.append(
            {
                "decision_id": d.id,
                "ts": ts_utc.isoformat(),
                "date_ist": ts_ist.date().isoformat(),
                "time_ist": ts_ist.strftime("%H:%M:%S"),
                "hour_bucket": _ist_hour_bucket(ts_ist),
                "profile_id": d.profile_id,
                "symbol": d.symbol,
                "sector": get_symbol_sector(d.symbol),
                "strategy": d.strategy,
                "action": d.action,
                "risk_gate_result": d.risk_gate_result,
                "confidence_score": float(d.confidence_score),
                "llm_reasoning": d.llm_reasoning,
            }
        )
    return rows


def _group_trade_stats(
    rows: Sequence[dict[str, Any]], key: str
) -> dict[str, dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        grouped[str(r.get(key) or "UNKNOWN")].append(r)

    summary: dict[str, dict[str, Any]] = {}
    for group_name in sorted(grouped):
        items = grouped[group_name]
        n = len(items)
        wins = sum(int(x["is_win"]) for x in items)
        net_paise = sum(int(x["realized_pnl_paise"]) for x in items)
        avg_r = round(sum(float(x["r_multiple"]) for x in items) / n, 3)
        avg_mae = round(sum(int(x["mae_paise"]) for x in items) / n)
        avg_mfe = round(sum(int(x["mfe_paise"]) for x in items) / n)
        summary[group_name] = {
            "trades": n,
            "wins": wins,
            "win_rate_pct": round((wins / n) * 100.0, 2),
            "net_pnl_paise": net_paise,
            "avg_r_multiple": avg_r,
            "avg_mae_paise": avg_mae,
            "avg_mfe_paise": avg_mfe,
        }
    return summary


def _count_by_field(rows: Sequence[dict[str, Any]], key: str) -> dict[str, int]:
    counts: dict[str, int] = defaultdict(int)
    for r in rows:
        counts[str(r.get(key) or "UNKNOWN")] += 1
    return {k: counts[k] for k in sorted(counts)}


def summarize_trades(
    trades: Sequence[dict[str, Any]],
    orders: Sequence[dict[str, Any]],
    decisions: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Compute overall KPIs, lifecycle counts, and segmented trade breakdowns."""
    n = len(trades)
    wins = sum(int(t["is_win"]) for t in trades)
    losses = n - wins
    win_rate_pct = round((wins / n) * 100.0, 2) if n > 0 else 0.0

    total_gross = sum(int(t["gross_pnl_paise"]) for t in trades)
    total_fees = sum(int(t["fees_paise"]) for t in trades)
    total_net = sum(int(t["realized_pnl_paise"]) for t in trades)

    gross_wins = sum(
        int(t["realized_pnl_paise"]) for t in trades if int(t["realized_pnl_paise"]) > 0
    )
    gross_losses = abs(
        sum(int(t["realized_pnl_paise"]) for t in trades if int(t["realized_pnl_paise"]) < 0)
    )
    profit_factor = round(gross_wins / gross_losses, 3) if gross_losses > 0 else None

    avg_r = round(sum(float(t["r_multiple"]) for t in trades) / n, 3) if n > 0 else 0.0
    avg_hold = round(sum(float(t["holding_minutes"]) for t in trades) / n, 2) if n > 0 else 0.0
    avg_mfe = round(sum(int(t["mfe_paise"]) for t in trades) / n) if n > 0 else 0
    avg_mae = round(sum(int(t["mae_paise"]) for t in trades) / n) if n > 0 else 0

    return {
        "total_trades": n,
        "wins": wins,
        "losses": losses,
        "win_rate_pct": win_rate_pct,
        "total_gross_pnl_paise": total_gross,
        "total_fees_paise": total_fees,
        "total_net_pnl_paise": total_net,
        "profit_factor": profit_factor,
        "avg_r_multiple": avg_r,
        "avg_holding_minutes": avg_hold,
        "avg_mfe_paise": avg_mfe,
        "avg_mae_paise": avg_mae,
        "total_orders": len(orders),
        "orders_by_status": _count_by_field(orders, "status"),
        "total_decisions": len(decisions),
        "decisions_by_action": _count_by_field(decisions, "action"),
        "decisions_by_gate": _count_by_field(decisions, "risk_gate_result"),
        "by_strategy": _group_trade_stats(trades, "strategy"),
        "by_exit_reason": _group_trade_stats(trades, "exit_reason"),
        "by_hour_bucket": _group_trade_stats(trades, "entry_hour_bucket"),
        "by_sector": _group_trade_stats(trades, "sector"),
    }


def _write_csv(path: Path, columns: Sequence[str], rows: Sequence[dict[str, Any]]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    return path


def _arrow_schema(table_kind: str) -> Any:
    import pyarrow as pa

    if table_kind == "trades":
        fields = [
            ("trade_id", pa.string()),
            ("profile_id", pa.string()),
            ("position_id", pa.string()),
            ("symbol", pa.string()),
            ("sector", pa.string()),
            ("side", pa.string()),
            ("strategy", pa.string()),
            ("horizon", pa.string()),
            ("mode", pa.string()),
            ("quantity", pa.int64()),
            ("opened_at", pa.string()),
            ("closed_at", pa.string()),
            ("entry_date_ist", pa.string()),
            ("entry_time_ist", pa.string()),
            ("entry_hour_bucket", pa.string()),
            ("entry_weekday", pa.string()),
            ("holding_minutes", pa.float64()),
            ("entry_price", pa.string()),
            ("exit_price", pa.string()),
            ("gross_pnl_paise", pa.int64()),
            ("realized_pnl_paise", pa.int64()),
            ("fees_paise", pa.int64()),
            ("realized_pnl_pct", pa.float64()),
            ("r_multiple", pa.float64()),
            ("exit_reason", pa.string()),
            ("is_win", pa.int64()),
            ("entry_order_type", pa.string()),
            ("entry_slippage_bps", pa.float64()),
            ("exit_order_type", pa.string()),
            ("exit_slippage_bps", pa.float64()),
            ("orders_for_position", pa.int64()),
            ("decision_id", pa.string()),
            ("decision_confidence", pa.float64()),
            ("decision_risk_gate_result", pa.string()),
            ("decision_reasoning", pa.string()),
            ("mfe_paise", pa.int64()),
            ("mae_paise", pa.int64()),
            ("mfe_pct", pa.float64()),
            ("mae_pct", pa.float64()),
            ("excursion_bars_count", pa.int64()),
            ("entry_indicators_warmed_up", pa.bool_()),
            ("entry_ema_fast", pa.string()),
            ("entry_ema_slow", pa.string()),
            ("entry_ema_spread_pct", pa.float64()),
            ("entry_rsi_14", pa.float64()),
            ("entry_atr_14", pa.string()),
            ("entry_atr_pct", pa.float64()),
            ("entry_vwap", pa.string()),
            ("entry_dist_from_vwap_pct", pa.float64()),
            ("entry_volume_ratio", pa.float64()),
        ]
    elif table_kind == "orders":
        fields = [
            ("order_id", pa.string()),
            ("profile_id", pa.string()),
            ("position_id", pa.string()),
            ("symbol", pa.string()),
            ("sector", pa.string()),
            ("side", pa.string()),
            ("order_type", pa.string()),
            ("quantity", pa.int64()),
            ("price", pa.string()),
            ("trigger_price", pa.string()),
            ("status", pa.string()),
            ("strategy", pa.string()),
            ("horizon", pa.string()),
            ("mode", pa.string()),
            ("placed_at", pa.string()),
            ("filled_at", pa.string()),
            ("filled_price", pa.string()),
            ("slippage_bps", pa.float64()),
            ("fees_paise", pa.int64()),
            ("reject_reason", pa.string()),
        ]
    else:
        fields = [
            ("decision_id", pa.string()),
            ("ts", pa.string()),
            ("date_ist", pa.string()),
            ("time_ist", pa.string()),
            ("hour_bucket", pa.string()),
            ("profile_id", pa.string()),
            ("symbol", pa.string()),
            ("sector", pa.string()),
            ("strategy", pa.string()),
            ("action", pa.string()),
            ("risk_gate_result", pa.string()),
            ("confidence_score", pa.float64()),
            ("llm_reasoning", pa.string()),
        ]
    return pa.schema([pa.field(name, dtype) for name, dtype in fields])


def _write_parquet(
    path: Path, table_kind: str, rows: Sequence[dict[str, Any]]
) -> Path:
    try:
        import pyarrow as pa
        import pyarrow.parquet as pq
    except ImportError as exc:
        raise RuntimeError(
            "pyarrow is required for Parquet export (install dev dependencies or pass --format csv)"
        ) from exc

    schema = _arrow_schema(table_kind)
    table = pa.Table.from_pylist(list(rows), schema=schema)
    pq.write_table(table, path)
    return path


def export_trade_bundle(
    session: Session,
    out_dir: Path | str,
    *,
    fmt: str = "both",
    profile_id: str | None = None,
    since: date | None = None,
    until: date | None = None,
) -> dict[str, Any]:
    """Export trades, orders, decision journal, and summary JSON to `out_dir`."""
    if fmt not in ("csv", "parquet", "both"):
        raise ValueError(f"Unsupported export format: {fmt}")

    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    trades = build_trades_dataset(session, profile_id=profile_id, since=since, until=until)
    orders = build_orders_dataset(session, profile_id=profile_id, since=since, until=until)
    decisions = build_decisions_dataset(
        session, profile_id=profile_id, since=since, until=until
    )
    summary = summarize_trades(trades, orders, decisions)

    files: list[str] = []
    specs: Iterable[tuple[str, str, Sequence[str], Sequence[dict[str, Any]]]] = (
        ("trades_features", "trades", TRADE_COLUMNS, trades),
        ("orders_ledger", "orders", ORDER_COLUMNS, orders),
        ("decisions_journal", "decisions", DECISION_COLUMNS, decisions),
    )
    for stem, kind, columns, data_rows in specs:
        if fmt in ("csv", "both"):
            csv_path = _write_csv(target_dir / f"{stem}.csv", columns, data_rows)
            files.append(str(csv_path))
        if fmt in ("parquet", "both"):
            pq_path = _write_parquet(target_dir / f"{stem}.parquet", kind, data_rows)
            files.append(str(pq_path))

    summary_path = target_dir / "summary.json"
    summary_payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "profile_id": profile_id,
        "since": since.isoformat() if since else None,
        "until": until.isoformat() if until else None,
        **summary,
    }
    summary_path.write_text(json.dumps(summary_payload, indent=2) + "\n", encoding="utf-8")
    files.append(str(summary_path))

    return {
        "summary": summary_payload,
        "files": files,
        "counts": {
            "trades": len(trades),
            "orders": len(orders),
            "decisions": len(decisions),
        },
    }


def _fmt_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    return f"{sign}INR {abs(paise) / 100:,.2f}"


def format_summary_report(summary: dict[str, Any]) -> str:
    """Render a clean ASCII/UTF-8 terminal report from `summarize_trades` output."""
    pf_label = str(summary["profit_factor"]) if summary["profit_factor"] is not None else "N/A"
    lines = [
        "PROJECT VANTAGE — PAPER TRADE ANALYTICS SUMMARY",
        "=" * 56,
        (
            f"Closed Trades : {summary['total_trades']} "
            f"(Wins: {summary['wins']}, Losses: {summary['losses']}, "
            f"Win Rate: {summary['win_rate_pct']:.2f}%)"
        ),
        (
            f"Net PnL       : {_fmt_inr(summary['total_net_pnl_paise'])} "
            f"(Gross: {_fmt_inr(summary['total_gross_pnl_paise'])}, "
            f"Fees: {_fmt_inr(summary['total_fees_paise'])})"
        ),
        (
            f"Profit Factor : {pf_label} | "
            f"Avg R: {summary['avg_r_multiple']:.3f} | "
            f"Avg Hold: {summary['avg_holding_minutes']:.1f}m"
        ),
        (
            f"Avg Excursion : MFE {_fmt_inr(summary['avg_mfe_paise'])} | "
            f"MAE {_fmt_inr(summary['avg_mae_paise'])}"
        ),
        f"Orders ({summary.get('total_orders', 0)})   : {summary.get('orders_by_status', {})}",
        (
            f"Decisions ({summary.get('total_decisions', 0)}): "
            f"actions={summary.get('decisions_by_action', {})}, "
            f"gates={summary.get('decisions_by_gate', {})}"
        ),
    ]

    for section_label, bucket_key in (
        ("By Strategy", "by_strategy"),
        ("By Exit Reason", "by_exit_reason"),
        ("By IST Entry Window", "by_hour_bucket"),
        ("By Sector", "by_sector"),
    ):
        buckets = summary.get(bucket_key, {})
        if not buckets:
            continue
        lines.append("")
        lines.append(f"{section_label}:")
        for name, stats in buckets.items():
            lines.append(
                f"  - {name:<24} n={stats['trades']:<3} "
                f"win={stats['win_rate_pct']:>6.2f}% "
                f"net={_fmt_inr(stats['net_pnl_paise']):>14} "
                f"avgR={stats['avg_r_multiple']:>+6.3f} "
                f"MFE={_fmt_inr(stats['avg_mfe_paise'])} "
                f"MAE={_fmt_inr(stats['avg_mae_paise'])}"
            )
    return "\n".join(lines)
