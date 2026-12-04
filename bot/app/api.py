"""WP-11: control plane routes (health, system status, config registry, audit log)."""

import base64
import hmac
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import String, and_, cast, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import config_service as cfg
from app.backtest.engine import BacktestEngine
from app.backtest.loader import load_bars_from_db, load_bars_from_parquet
from app.backtest.models import BacktestConfig
from app.backtest.store import (
    get_backtest_run_detail,
    list_backtest_runs,
    save_backtest_run,
)
from app.burnin_report import build_burnin_report
from app.charts_service import get_chart_candles_data
from app.db import get_session
from app.earnings.detector import EarningsDetector
from app.earnings.extractor import EarningsReportExtractor
from app.earnings.store import (
    bulk_upsert_earnings_events,
    get_earnings_reports,
    load_active_blackouts,
    load_earnings_calendar,
    load_recent_earnings_signals,
    load_risk_earnings_calendar,
)
from app.llm import get_calls_today
from app.market_clock import (
    IST,
    expected_ticks_so_far,
    ist_midnight,
    now_ist,
    session_phase,
)
from app.models import (
    AuditLog,
    Candle5m,
    ConfigRegistry,
    DecisionJournal,
    NewsItem,
    NewsScore,
    Order,
    PaperAccountState,
    Position,
    Profile,
    SystemState,
    TickRun,
    Trade,
    utcnow,
)
from app.news.entity_linker import NIFTY50_ALIASES
from app.news.pipeline import NewsIngestionPipeline
from app.news.scorer import NewsScorer
from app.paper.account import PaperAccount
from app.quota_meters import estimate_monthly_compute_meters, get_effective_llm_limit
from app.risk import MarketRiskState, PortfolioRiskContext, RiskEngine
from app.risk.sectors import get_symbol_sector
from app.schemas import (
    AuditLogEntry,
    BacktestDetailResponse,
    BacktestRunRequest,
    BacktestSummaryResponse,
    BurnInReportResponse,
    ChartCandlesResponse,
    ClosedTradeResponse,
    ConfigEntry,
    ConfigUpdateRequest,
    ConfigUpdateResponse,
    DailyDigestRequest,
    DecisionJournalEntry,
    EarningsDetectionResponse,
    EarningsDriftSignalResponse,
    EarningsEventResponse,
    EarningsExtractRequest,
    EarningsExtractResponse,
    EarningsReportResponse,
    ExitAlertRequest,
    FreeTierMeters,
    HealthResponse,
    NewsFetchResponse,
    NewsItemResponse,
    NewsScoreResponse,
    OrderResponse,
    PortfolioSummaryResponse,
    PositionResponse,
    ProfileResponse,
    RiskMetricsResponse,
    SystemStatusResponse,
    TradeAlertRequest,
    UniverseSymbolResponse,
)
from app.security import require_admin
from app.settings import Settings, get_settings
from app.telegram_client import make_inline_approval_keyboard, send_telegram_message
from app.telegram_service import (
    format_daily_digest,
    process_telegram_update,
    send_daily_digest,
    send_exit_alert,
    send_trade_alert,
)
from app.universe import NIFTY50

router = APIRouter(prefix="/api/v1")

# During market hours, no successful tick for this long means the scheduler is failing.
STALE_TICK_SECONDS = 180


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


@router.get("/health", response_model=HealthResponse, tags=["system"])
def get_health(session: Session = Depends(get_session)) -> HealthResponse:
    now = now_ist()
    phase = session_phase(now)
    try:
        session.execute(text("SELECT 1"))
        state = session.get(SystemState, 1)
        last_ok = session.scalar(
            select(func.max(TickRun.finished_at)).where(TickRun.status == "OK")
        )
        db_ok = True
    except SQLAlchemyError:
        state, last_ok, db_ok = None, None, False

    last_ok = _aware(last_ok)
    if state is not None and state.halted:
        overall = "halted"
    elif not db_ok:
        overall = "degraded"
    elif phase in ("open", "closing") and (
        last_ok is None or (now - last_ok).total_seconds() > STALE_TICK_SECONDS
    ):
        overall = "degraded"
    else:
        overall = "ok"

    return HealthResponse(
        status=overall,
        mode=state.mode if state else "PAPER",
        session=phase,
        server_time=now,
        db_connected=db_ok,
        last_tick_time=last_ok.astimezone(IST) if last_ok else None,
    )


@router.get("/system/status", response_model=SystemStatusResponse, tags=["system"])
def get_system_status(
    session: Session = Depends(get_session), settings: Settings = Depends(get_settings)
) -> SystemStatusResponse:
    now = now_ist()
    since = ist_midnight(now).astimezone(UTC)
    ok_today = session.scalar(
        select(func.count()).select_from(TickRun)
        .where(TickRun.started_at >= since, TickRun.status == "OK")
    ) or 0
    last_latency = session.scalar(
        select(TickRun.latency_ms).where(TickRun.status == "OK")
        .order_by(TickRun.started_at.desc()).limit(1)
    )
    render_used, neon_used = estimate_monthly_compute_meters(session, now.astimezone(UTC))
    llm_limit = get_effective_llm_limit(session, settings)
    return SystemStatusResponse(
        tick_count_today=ok_today,
        missed_ticks_today=max(0, expected_ticks_so_far(now) - ok_today),
        last_tick_latency_ms=last_latency or 0,
        free_tier_meters=FreeTierMeters(
            render_hours_used=render_used, render_hours_limit=settings.render_hours_limit,
            neon_cu_hours_used=neon_used, neon_cu_hours_limit=settings.neon_cu_hours_limit,
            llm_calls_today=get_calls_today(session), llm_calls_limit=llm_limit,
        ),
    )


@router.get("/profiles", response_model=list[ProfileResponse], tags=["trading"])
def get_profiles(session: Session = Depends(get_session)) -> list[ProfileResponse]:
    """List available trading profiles (e.g. default paper ₹1L, live staged pilot)."""
    profiles = list(session.scalars(select(Profile).order_by(Profile.id)))
    return [ProfileResponse.model_validate(p) for p in profiles]


@router.get("/universe", response_model=list[UniverseSymbolResponse], tags=["trading"])
def get_universe(
    profile_id: str = "default",
    session: Session = Depends(get_session),
) -> list[UniverseSymbolResponse]:
    """Return canonical NIFTY 50 symbols with latest marks and previous-close % change."""
    state_row = session.get(PaperAccountState, profile_id)
    if state_row is None and profile_id != "default":
        state_row = session.get(PaperAccountState, "default")

    marks: dict[str, Decimal] = {}
    last_updated: datetime | None = None
    if state_row and isinstance(state_row.snapshot, dict):
        snap = state_row.snapshot.get("account", state_row.snapshot)
        if isinstance(snap, dict) and isinstance(snap.get("last_close"), dict):
            marks = {k: Decimal(str(v)) for k, v in snap["last_close"].items()}
        raw_ts = state_row.snapshot.get("last_bar_ts")
        if raw_ts:
            try:
                last_updated = _aware(datetime.fromisoformat(str(raw_ts)))
            except ValueError:
                last_updated = None

    ref_ist_date = (last_updated.astimezone(IST) if last_updated else datetime.now(IST)).date()
    day_start_ist = datetime.combine(ref_ist_date, time(0, 0), tzinfo=IST)

    prev_ts_subq = (
        select(Candle5m.symbol, func.max(Candle5m.ts).label("max_ts"))
        .where(Candle5m.ts < day_start_ist)
        .group_by(Candle5m.symbol)
        .subquery()
    )
    prev_rows = session.execute(
        select(Candle5m.symbol, Candle5m.close).join(
            prev_ts_subq,
            (Candle5m.symbol == prev_ts_subq.c.symbol)
            & (Candle5m.ts == prev_ts_subq.c.max_ts),
        )
    ).all()
    prev_closes: dict[str, Decimal] = {sym: close for sym, close in prev_rows}

    results: list[UniverseSymbolResponse] = []
    for symbol in sorted(NIFTY50.keys()):
        name = NIFTY50_ALIASES.get(symbol, [symbol])[0]
        sector = get_symbol_sector(symbol)

        if symbol in marks:
            ltp_dec = marks[symbol]
            prev = prev_closes.get(symbol)
            change_pct = (
                round(float((ltp_dec - prev) / prev * 100), 2)
                if prev is not None and prev > Decimal("0")
                else None
            )
        elif symbol in prev_closes:
            ltp_dec = prev_closes[symbol]
            change_pct = None
        else:
            ltp_dec = None
            change_pct = None

        results.append(
            UniverseSymbolResponse(
                symbol=symbol,
                name=name,
                sector=sector,
                ltp=f"{ltp_dec:.2f}" if ltp_dec is not None else None,
                change_pct=change_pct,
                last_updated=last_updated,
            )
        )
    return results


@router.get("/charts/candles", response_model=ChartCandlesResponse, tags=["trading"])
def get_chart_candles(
    symbol: str = Query(..., min_length=1),
    timeframe: Literal["1m", "5m", "15m", "1D"] = Query(default="5m"),
    limit: int = Query(default=200, ge=10, le=500),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> ChartCandlesResponse:
    """Return historical and 60s-cached live intraday candles with indicator snapshot."""
    sym = symbol.strip().upper()
    if sym not in NIFTY50:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Symbol '{symbol}' is not in the NIFTY 50 universe",
        )
    return get_chart_candles_data(
        session,
        sym,
        timeframe=timeframe,
        limit=limit,
        upstox_token=settings.upstox_analytics_token,
    )


@router.get(
    "/portfolio/summary",
    response_model=PortfolioSummaryResponse,
    tags=["trading"],
)
def get_portfolio_summary(
    profile_id: str = "default",
    session: Session = Depends(get_session),
) -> PortfolioSummaryResponse:
    profile = session.get(Profile, profile_id)
    if profile is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Profile '{profile_id}' not found",
        )
    state_row = session.get(PaperAccountState, profile_id)
    if state_row and state_row.snapshot:
        snap = (
            state_row.snapshot.get("account", state_row.snapshot)
            if isinstance(state_row.snapshot, dict)
            else state_row.snapshot
        )
        acct = PaperAccount.from_snapshot(snap)
        total_equity = acct.equity_paise()
        available_margin = acct.cash_paise
        today_since = ist_midnight(now_ist()).astimezone(UTC)
        today_realized_paise = int(
            session.scalar(
                select(func.coalesce(func.sum(Trade.realized_pnl_paise), 0)).where(
                    Trade.profile_id == profile_id,
                    Trade.closed_at >= today_since,
                )
            )
            or 0
        )
        day_pnl = today_realized_paise + acct.unrealized_paise()
        sod_equity = total_equity - day_pnl
        day_pct = round((day_pnl / sod_equity) * 100, 2) if sod_equity > 0 else 0.0
        open_count = len(acct.positions)
        peak_equity = (
            acct.peak_equity_paise
            if acct.peak_equity_paise > 0
            else max(total_equity, acct.starting_capital_paise)
        )
        return PortfolioSummaryResponse(
            initial_capital_paise=acct.starting_capital_paise,
            total_equity_paise=total_equity,
            available_margin_paise=available_margin,
            day_pnl_paise=day_pnl,
            day_pnl_pct=day_pct,
            currency="INR",
            open_positions_count=open_count,
            peak_equity_paise=peak_equity,
        )

    return PortfolioSummaryResponse(
        initial_capital_paise=profile.starting_capital_paise,
        total_equity_paise=profile.starting_capital_paise,
        available_margin_paise=profile.starting_capital_paise,
        day_pnl_paise=0,
        day_pnl_pct=0.0,
        currency="INR",
        open_positions_count=0,
        peak_equity_paise=profile.starting_capital_paise,
    )


@router.get(
    "/positions",
    response_model=list[PositionResponse],
    tags=["trading"],
)
def get_positions(
    profile_id: str | None = None,
    session: Session = Depends(get_session),
) -> list[PositionResponse]:
    query = select(Position).order_by(Position.opened_at.desc())
    if profile_id:
        query = query.where(Position.profile_id == profile_id)
    positions = list(session.scalars(query))

    target_profile = profile_id or "default"
    st = session.get(PaperAccountState, target_profile)
    marks: dict[str, Decimal] = {}
    if st and st.snapshot and isinstance(st.snapshot, dict):
        snap = st.snapshot.get("account", st.snapshot)
        if isinstance(snap, dict) and "last_close" in snap:
            marks = {k: Decimal(str(v)) for k, v in snap["last_close"].items()}

    results: list[PositionResponse] = []
    for pos in positions:
        curr = marks.get(pos.symbol, pos.entry_price)
        if pos.side == "BUY":
            diff = curr - pos.entry_price
            pnl_pct = (
                round(float(diff / pos.entry_price * 100), 2)
                if pos.entry_price > Decimal("0")
                else 0.0
            )
            pnl_paise = int(diff * pos.quantity * 100)
        else:
            diff = pos.entry_price - curr
            pnl_pct = (
                round(float(diff / pos.entry_price * 100), 2)
                if pos.entry_price > Decimal("0")
                else 0.0
            )
            pnl_paise = int(diff * pos.quantity * 100)

        results.append(
            PositionResponse(
                id=pos.id,
                profile_id=pos.profile_id,
                symbol=pos.symbol,
                side=pos.side,
                horizon=pos.horizon,
                quantity=pos.quantity,
                entry_price=f"{pos.entry_price:.2f}",
                current_price=f"{curr:.2f}",
                unrealized_pnl_paise=pnl_paise,
                unrealized_pnl_pct=pnl_pct,
                stop_loss=f"{pos.stop_loss:.2f}",
                target=f"{pos.target:.2f}",
                strategy=pos.strategy,
                opened_at=pos.opened_at,
            )
        )
    return results


@router.get(
    "/orders",
    response_model=list[OrderResponse],
    tags=["trading"],
)
def get_orders(
    profile_id: str | None = None,
    session: Session = Depends(get_session),
) -> list[OrderResponse]:
    query = select(Order).order_by(Order.placed_at.desc()).limit(100)
    if profile_id:
        query = query.where(Order.profile_id == profile_id)
    orders = list(session.scalars(query))
    return [
        OrderResponse(
            id=o.id,
            profile_id=o.profile_id,
            symbol=o.symbol,
            side=o.side,
            horizon=o.horizon,
            order_type=o.order_type,
            quantity=o.quantity,
            price=f"{o.price:.2f}",
            trigger_price=f"{o.trigger_price:.2f}" if o.trigger_price is not None else None,
            status=o.status,
            strategy=o.strategy,
            placed_at=o.placed_at,
            filled_at=o.filled_at,
            filled_price=f"{o.filled_price:.2f}" if o.filled_price is not None else None,
            slippage_bps=float(o.slippage_bps) if o.slippage_bps is not None else None,
        )
        for o in orders
    ]


@router.get(
    "/trades/history",
    response_model=list[ClosedTradeResponse],
    tags=["trading"],
)
def get_trades_history(
    profile_id: str | None = None,
    session: Session = Depends(get_session),
) -> list[ClosedTradeResponse]:
    query = select(Trade).order_by(Trade.closed_at.desc()).limit(100)
    if profile_id:
        query = query.where(Trade.profile_id == profile_id)
    trades = list(session.scalars(query))
    return [
        ClosedTradeResponse(
            id=t.id,
            profile_id=t.profile_id,
            symbol=t.symbol,
            side=t.side,
            horizon=t.horizon,
            quantity=t.quantity,
            entry_price=f"{t.entry_price:.2f}",
            exit_price=f"{t.exit_price:.2f}",
            realized_pnl_paise=t.realized_pnl_paise,
            realized_pnl_pct=round(
                float((t.exit_price - t.entry_price) / t.entry_price * 100)
                if t.side == "BUY"
                else float((t.entry_price - t.exit_price) / t.entry_price * 100),
                2,
            )
            if t.entry_price > Decimal("0")
            else 0.0,
            strategy=t.strategy,
            opened_at=t.opened_at,
            closed_at=t.closed_at,
            exit_reason=t.exit_reason,
            r_multiple=float(t.r_multiple),
        )
        for t in trades
    ]


@router.get("/config/schema", tags=["config"])
def get_config_schema(session: Session = Depends(get_session)) -> dict:
    return cfg.json_schema(cfg.list_entries(session))


@router.get("/config", response_model=list[ConfigEntry], tags=["config"])
def get_config(session: Session = Depends(get_session)) -> list[ConfigEntry]:
    return [ConfigEntry.model_validate(e) for e in cfg.list_entries(session)]


@router.put(
    "/config/{key}",
    response_model=ConfigUpdateResponse,
    tags=["config"],
    responses={202: {"model": ConfigUpdateResponse}, 401: {}, 404: {}, 409: {}, 422: {}},
)
def put_config(
    key: str,
    body: ConfigUpdateRequest,
    response: Response,
    session: Session = Depends(get_session),
    actor: str = Depends(require_admin),
) -> ConfigUpdateResponse:
    try:
        entry, req = cfg.request_update(
            session, key, body.value, body.expected_version, actor, body.reason
        )
    except cfg.ConfigError as exc:
        raise HTTPException(exc.http_status, str(exc)) from exc

    if req is None:
        return ConfigUpdateResponse(status="APPLIED", entry=ConfigEntry.model_validate(entry))

    response.status_code = status.HTTP_202_ACCEPTED

    # Broadcast notification to Telegram operator
    msg_text = (
        "⚠️ <b>SENSITIVE CONFIG CHANGE REQUESTED</b>\n\n"
        f"• <b>Key:</b> <code>{entry.key}</code>\n"
        f"• <b>Current Value:</b> <code>{entry.value}</code>\n"
        f"• <b>Requested Value:</b> <code>{req.new_value}</code>\n"
        f"• <b>Requested By:</b> <code>{actor}</code>\n"
        f"• <b>Reason:</b> {req.reason or 'None'}\n"
        f"• <b>Request ID:</b> <code>{req.id}</code>\n\n"
        f"Approve: /confirm_{req.id}\n"
        f"Reject: /reject_{req.id}"
    )
    send_telegram_message(msg_text, reply_markup=make_inline_approval_keyboard(req.id))

    return ConfigUpdateResponse(
        status="PENDING_CONFIRMATION",
        entry=ConfigEntry.model_validate(entry),
        change_request_id=req.id,
        expires_at=req.expires_at,
    )


class AuthVerifyResponse(BaseModel):
    ok: bool
    actor: str


@router.post(
    "/auth/verify",
    response_model=AuthVerifyResponse,
    tags=["system"],
    responses={401: {}, 429: {}, 503: {}},
)
def verify_admin_auth(actor: str = Depends(require_admin)) -> AuthVerifyResponse:
    """Verify operator admin Bearer credentials without mutating state."""
    return AuthVerifyResponse(ok=True, actor=actor)


@router.get("/audit", response_model=list[AuditLogEntry], tags=["config"])
def get_audit(
    limit: int = Query(100, ge=1, le=500),
    target: str | None = None,
    session: Session = Depends(get_session),
    _: str = Depends(require_admin),
) -> list[AuditLogEntry]:
    q = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if target:
        q = q.where(AuditLog.target == target)
    return [AuditLogEntry.model_validate(r) for r in session.scalars(q)]


# --- Telegram Bot Webhook & Alerts (WP-13) ---


class TelegramAlertRequest(BaseModel):
    text: str
    chat_id: str | int | None = None


@router.post("/telegram/webhook", tags=["telegram"])
def post_telegram_webhook(
    update_data: dict[str, Any],
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> dict[str, bool]:
    """Receives incoming updates from Telegram Bot Webhook."""
    if not settings.telegram_webhook_secret:
        if settings.bot_env == "prod":
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "Telegram webhook secret not configured in production",
            )
    else:
        token = request.headers.get("X-Telegram-Bot-Api-Secret-Token")
        if not token or not hmac.compare_digest(token, settings.telegram_webhook_secret):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Invalid webhook secret token")

    chat_id, resp_text, markup = process_telegram_update(update_data, session, settings)
    if chat_id and resp_text:
        send_telegram_message(resp_text, reply_markup=markup, chat_id=chat_id)

    return {"ok": True}


@router.post("/telegram/alert", tags=["telegram"])
def post_telegram_alert(
    body: TelegramAlertRequest,
    _: str = Depends(require_admin),
) -> dict[str, Any]:
    """Broadcast an alert message to the primary Telegram operator channel."""
    sent = send_telegram_message(body.text, chat_id=body.chat_id)
    return {"ok": True, "sent": sent}


@router.post("/telegram/alert/trade", tags=["telegram"])
def post_telegram_trade_alert(
    body: TradeAlertRequest,
    _: str = Depends(require_admin),
) -> dict[str, Any]:
    """Broadcast an entry trade alert to the operator Telegram channel."""
    sent = send_trade_alert(
        symbol=body.symbol,
        side=body.side,
        quantity=body.quantity,
        entry_price=body.entry_price,
        stop_loss=body.stop_loss,
        target=body.target,
        risk_paise=body.risk_paise,
        risk_pct=body.risk_pct,
        size_pct=body.size_pct,
        strategy=body.strategy,
        confidence=body.confidence,
        reasons=body.reasons,
        risk_gate_status=body.risk_gate_status,
        journal_id=body.journal_id,
        tick_time=body.tick_time,
        profile_id=body.profile_id,
        horizon=body.horizon,
        mode=body.mode,
    )
    return {"ok": True, "sent": sent}


@router.post("/telegram/alert/exit", tags=["telegram"])
def post_telegram_exit_alert(
    body: ExitAlertRequest,
    _: str = Depends(require_admin),
) -> dict[str, Any]:
    """Broadcast an exit / square-off alert to the operator Telegram channel."""
    sent = send_exit_alert(
        symbol=body.symbol,
        side=body.side,
        quantity=body.quantity,
        entry_price=body.entry_price,
        exit_price=body.exit_price,
        realized_pnl_paise=body.realized_pnl_paise,
        realized_pnl_pct=body.realized_pnl_pct,
        exit_reason=body.exit_reason,
        strategy=body.strategy,
        r_multiple=body.r_multiple,
        holding_time=body.holding_time,
        profile_id=body.profile_id,
        horizon=body.horizon,
        mode=body.mode,
    )
    return {"ok": True, "sent": sent}


@router.post("/telegram/digest", tags=["telegram"])
def post_telegram_daily_digest(
    body: DailyDigestRequest | None = None,
    session: Session = Depends(get_session),
    _: str = Depends(require_admin),
) -> dict[str, Any]:
    """Generate and broadcast the daily market performance digest."""
    target_d = None
    if body and body.target_date:
        target_d = datetime.strptime(body.target_date, "%Y-%m-%d").date()
    sent = send_daily_digest(session, target_date=target_d)
    digest_text = format_daily_digest(session, target_date=target_d)
    return {"ok": True, "sent": sent, "digest": digest_text}


@router.get(
    "/journal/decisions",
    response_model=list[DecisionJournalEntry],
    tags=["journal"],
)
def get_decision_journal(
    limit: int = Query(default=50, ge=1, le=200),
    symbol: str | None = None,
    strategy: str | None = None,
    profile_id: str = "default",
    session: Session = Depends(get_session),
) -> list[DecisionJournalEntry]:
    """Autonomous trade decision audit journal with technical/LLM rationale."""
    query = (
        select(DecisionJournal)
        .where(DecisionJournal.profile_id == profile_id)
        .order_by(DecisionJournal.ts.desc())
        .limit(limit)
    )
    if symbol:
        query = query.where(DecisionJournal.symbol == symbol.upper())
    if strategy:
        query = query.where(DecisionJournal.strategy == strategy)

    rows = session.scalars(query).all()
    return [
        DecisionJournalEntry(
            id=r.id,
            timestamp=r.ts,
            symbol=r.symbol,
            strategy=r.strategy,
            action=r.action,
            risk_gate_result=r.risk_gate_result,
            confidence_score=float(r.confidence_score),
            llm_reasoning=r.llm_reasoning,
        )
        for r in rows
    ]


@router.get(
    "/risk/metrics",
    response_model=RiskMetricsResponse,
    tags=["risk"],
)
def get_risk_metrics(
    profile_id: str = "default",
    session: Session = Depends(get_session),
) -> RiskMetricsResponse:
    """Real-time risk metrics, leverage, drawdown circuit breakers, and gate statuses."""
    # 1. Config entries
    entries = {e.key: e.value for e in cfg.list_entries(session)}

    # 2. Halt status
    sys_state = session.get(SystemState, 1)
    is_halted = sys_state.halted if sys_state is not None else False

    # 3. Account state
    row = session.get(PaperAccountState, profile_id)
    if row is not None and isinstance(row.snapshot, dict):
        snap = row.snapshot.get("account", row.snapshot)
        acct = PaperAccount.from_snapshot(snap)
    else:
        profile_row = session.get(Profile, profile_id)
        capital = profile_row.starting_capital_paise if profile_row else 100_000_00
        acct = PaperAccount(profile_id, capital)

    now = utcnow()
    today_since = ist_midnight(now_ist()).astimezone(UTC)
    today_realized_paise = int(
        session.scalar(
            select(func.coalesce(func.sum(Trade.realized_pnl_paise), 0)).where(
                Trade.profile_id == profile_id,
                Trade.closed_at >= today_since,
            )
        )
        or 0
    )
    total_equity = acct.equity_paise()
    day_pnl = today_realized_paise + acct.unrealized_paise()
    sod_equity = total_equity - day_pnl
    if sod_equity <= 0:
        sod_equity = acct.starting_capital_paise

    recent_trades = list(acct.closed_trades)
    if not recent_trades:
        db_trades = list(
            session.scalars(
                select(Trade)
                .where(Trade.profile_id == profile_id)
                .order_by(Trade.closed_at.desc())
                .limit(50)
            ).all()
        )
        db_trades.reverse()
        recent_trades = db_trades

    portfolio = PortfolioRiskContext.from_account(
        acct,
        daily_realized_pnl_paise=today_realized_paise,
        start_of_day_equity_paise=sod_equity,
        closed_trades=recent_trades,
        as_of=now,
    )
    blackout_days = int(entries.get("universe.earnings_blackout_days", 1))
    as_of_date = now.astimezone(IST).date()
    earnings_cal = load_risk_earnings_calendar(
        session, symbols=NIFTY50, as_of=as_of_date, blackout_days=blackout_days
    )
    market_state = MarketRiskState(now=now, earnings_calendar=earnings_cal)

    engine = RiskEngine(config=entries)
    return engine.compute_risk_metrics(
        portfolio, market_state, config=entries, halt_triggered=is_halted
    )


@router.get(
    "/news",
    response_model=list[NewsItemResponse],
    summary="AI-scored financial news stream with sentiment and materiality classification",
    operation_id="getNews",
    tags=["news"],
)
def get_news(
    ticker: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    since: datetime | None = None,
    session: Session = Depends(get_session),
) -> list[NewsItemResponse]:
    """Retrieve scored financial news items conforming to OpenAPI NewsItem schema."""
    if ticker:
        sym = ticker.upper()
        # Join specifically matching scores for this symbol
        query = (
            select(NewsItem, NewsScore)
            .outerjoin(
                NewsScore,
                and_(NewsScore.news_id == NewsItem.id, NewsScore.ticker == sym),
            )
            .where(
                NewsItem.is_duplicate.is_(False),
                (NewsItem.primary_ticker == sym)
                | (NewsScore.ticker == sym)
                | (cast(NewsItem.tickers, String).like(f'%"{sym}"%')),
            )
        )
    else:
        query = (
            select(NewsItem, NewsScore)
            .outerjoin(NewsScore, NewsScore.news_id == NewsItem.id)
            .where(NewsItem.is_duplicate.is_(False))
        )

    if since:
        since_utc = since if since.tzinfo else since.replace(tzinfo=UTC)
        query = query.where(NewsItem.published_at >= since_utc)

    query = query.order_by(NewsItem.published_at.desc()).limit(limit)
    rows = session.execute(query).all()

    results: list[NewsItemResponse] = []
    for item, score in rows:
        if ticker:
            sym = ticker.upper()
            if score:
                target_ticker = score.ticker
            elif item.tickers and sym in item.tickers:
                target_ticker = sym
            else:
                target_ticker = item.primary_ticker or "NIFTY50"
        else:
            target_ticker = (
                score.ticker
                if score
                else (item.primary_ticker or (item.tickers[0] if item.tickers else "NIFTY50"))
            )
        sentiment_score = float(score.sentiment_score) if score else 0.0
        sentiment_label = score.sentiment_label if score else "NEUTRAL"
        materiality = score.materiality if score else "LOW"

        # Map event_type to OpenAPI enum or item category
        if score:
            event_type = score.event_type
        elif item.category == "EXCHANGE":
            event_type = "CONTRACT_WIN"
        elif item.category == "REGULATOR":
            event_type = "REGULATORY"
        else:
            event_type = "MACRO"

        results.append(
            NewsItemResponse(
                id=item.id,
                headline=item.title,
                source=item.source,
                timestamp=item.published_at,
                ticker=target_ticker,
                sentiment_score=sentiment_score,
                sentiment_label=sentiment_label,
                materiality=materiality,
                event_type=event_type,
            )
        )
    return results


@router.post(
    "/news/fetch",
    response_model=NewsFetchResponse,
    dependencies=[Depends(require_admin)],
    tags=["news"],
)
def trigger_news_fetch(
    session: Session = Depends(get_session),
) -> NewsFetchResponse:
    """Manually triggers news ingestion pipeline across all configured active feeds."""
    pipeline = NewsIngestionPipeline()
    stats = pipeline.run(session=session)
    return NewsFetchResponse(
        fetched_count=stats.fetched_count,
        normalized_count=stats.normalized_count,
        linked_count=stats.linked_count,
        relevant_count=stats.relevant_count,
        duplicate_count=stats.duplicate_count,
        persisted_count=stats.persisted_count,
        errors=stats.errors,
    )


@router.post(
    "/news/score",
    response_model=NewsScoreResponse,
    dependencies=[Depends(require_admin)],
    tags=["news"],
)
def trigger_news_score(
    limit: int = Query(default=45, ge=1, le=150),
    batch_size: int = Query(default=15, ge=1, le=30),
    session: Session = Depends(get_session),
) -> NewsScoreResponse:
    """Manually triggers batched LLM scoring across pending unscored news items."""
    scorer = NewsScorer()
    _, stats = scorer.score_unscored_items(
        session=session,
        limit=limit,
        batch_size=batch_size,
    )
    return NewsScoreResponse(
        items_evaluated=stats.items_evaluated,
        items_scored=stats.items_scored,
        scores_created=stats.scores_created,
        batches_executed=stats.batches_executed,
        llm_calls=stats.llm_calls,
        quota_exceeded=stats.quota_exceeded,
        errors=stats.errors,
    )


# ---------------------------------------------------------------------- earnings (WP-50)


@router.get(
    "/earnings/calendar",
    response_model=list[EarningsEventResponse],
    summary="NIFTY 50 corporate quarterly earnings calendar and surprise history",
    operation_id="getEarningsCalendar",
    tags=["earnings"],
)
def get_earnings_calendar(
    symbol: str | None = None,
    include_announced: bool = True,
    session: Session = Depends(get_session),
) -> list[EarningsEventResponse]:
    """Retrieve NIFTY 50 quarterly corporate earnings calendar and reaction history."""
    cfg_row = session.get(ConfigRegistry, "universe.earnings_blackout_days")
    blackout_days = int(cfg_row.value) if cfg_row and cfg_row.value is not None else 1

    now_ist = utcnow().astimezone(IST)
    symbols = [symbol.upper()] if symbol else None

    # Load from database, dynamically evaluating Gate RC-09 blackout window
    events = load_earnings_calendar(
        session=session,
        symbols=symbols,
        as_of=now_ist.date(),
        blackout_days=blackout_days,
        include_announced=include_announced,
    )
    return [EarningsEventResponse(**ev.to_dict()) for ev in events]


@router.get(
    "/earnings/blackouts",
    response_model=list[EarningsEventResponse],
    summary="Active Gate RC-09 earnings blackout windows blocking new entries",
    operation_id="getEarningsBlackouts",
    tags=["earnings"],
)
def get_earnings_blackouts(
    session: Session = Depends(get_session),
) -> list[EarningsEventResponse]:
    """Retrieve active Gate RC-09 corporate earnings blackout events blocking new entries."""
    cfg_row = session.get(ConfigRegistry, "universe.earnings_blackout_days")
    blackout_days = int(cfg_row.value) if cfg_row and cfg_row.value is not None else 1

    now_ist = utcnow().astimezone(IST)
    active_events = load_active_blackouts(
        session=session,
        as_of=now_ist.date(),
        blackout_days=blackout_days,
    )
    return [EarningsEventResponse(**ev.to_dict()) for ev in active_events]


@router.post(
    "/earnings/detect",
    response_model=EarningsDetectionResponse,
    dependencies=[Depends(require_admin)],
    summary="Detect corporate earnings board meetings and results from news announcements",
    operation_id="detectEarningsAnnouncements",
    tags=["earnings"],
)
def detect_earnings_announcements(
    limit: int = Query(default=100, ge=1, le=500),
    session: Session = Depends(get_session),
) -> EarningsDetectionResponse:
    """Scan recent news items and announcements for corporate board meetings and results."""
    cfg_row = session.get(ConfigRegistry, "universe.earnings_blackout_days")
    blackout_days = int(cfg_row.value) if cfg_row and cfg_row.value is not None else 1

    from app.models import NewsItem

    rows = session.execute(
        select(NewsItem)
        .order_by(NewsItem.published_at.desc())
        .limit(limit)
    ).scalars().all()

    announcements = [
        {
            "id": r.id,
            "title": r.title,
            "summary": r.summary,
            "published_at": r.published_at,
            "source": r.source,
            "primary_ticker": r.primary_ticker,
        }
        for r in rows
    ]

    detector = EarningsDetector(blackout_days=blackout_days)
    detected_events = detector.detect_batch(announcements)

    if detected_events:
        bulk_upsert_earnings_events(session, detected_events)
        session.commit()

    return EarningsDetectionResponse(
        detected_count=len(detected_events),
        events=[EarningsEventResponse(**ev.to_dict()) for ev in detected_events],
    )


@router.get(
    "/earnings/reports",
    response_model=list[EarningsReportResponse],
    summary="Quarterly corporate earnings financial statements and extracted metrics",
    operation_id="getEarningsReports",
    tags=["earnings"],
)
def get_earnings_reports_endpoint(
    symbol: str | None = None,
    fiscal_quarter: str | None = None,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[EarningsReportResponse]:
    """Retrieve extracted quarterly financial statements and metrics for NIFTY 50 equities."""
    reports = get_earnings_reports(
        session=session,
        symbol=symbol,
        fiscal_quarter=fiscal_quarter,
        limit=limit,
    )
    return [EarningsReportResponse(**r.to_dict()) for r in reports]


@router.get(
    "/earnings/reports/{symbol}",
    response_model=list[EarningsReportResponse],
    summary="Historical quarterly corporate earnings financial statements for a symbol",
    operation_id="getEarningsReportsBySymbol",
    tags=["earnings"],
)
def get_earnings_reports_by_symbol(
    symbol: str,
    limit: int = Query(default=20, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[EarningsReportResponse]:
    """Retrieve historical quarterly corporate financial statements for a specific ticker."""
    reports = get_earnings_reports(
        session=session,
        symbol=symbol,
        limit=limit,
    )
    return [EarningsReportResponse(**r.to_dict()) for r in reports]


@router.post(
    "/earnings/extract",
    response_model=EarningsExtractResponse,
    dependencies=[Depends(require_admin)],
    summary="Forensic extraction of quarterly financial reports from text, PDF, or XBRL",
    operation_id="extractEarningsReport",
    tags=["earnings"],
)
def extract_earnings_report_endpoint(
    payload: EarningsExtractRequest,
    session: Session = Depends(get_session),
) -> EarningsExtractResponse:
    """Extract structured financial results (revenue, EBITDA, PAT, margins, YoY/QoQ) from filing."""
    content: str | bytes = ""
    source_type = "TEXT"

    if payload.pdf_base64:
        try:
            content = base64.b64decode(payload.pdf_base64)
            source_type = "PDF"
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid base64 encoded PDF payload: {e}",
            ) from e
    elif payload.xbrl_xml:
        content = payload.xbrl_xml
        source_type = "XBRL"
    elif payload.text:
        content = payload.text
        source_type = "TEXT"
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Must provide at least one of 'text', 'pdf_base64', or 'xbrl_xml'",
        )

    extractor = EarningsReportExtractor()
    report, meta = extractor.extract(
        content=content,
        ticker=payload.ticker,
        quarter=payload.quarter,
        source_type=source_type,
        session=session,
        use_llm=payload.use_llm,
        save=payload.save,
    )

    return EarningsExtractResponse(
        report=EarningsReportResponse(**report.to_dict()),
        extraction_model=str(meta.get("extraction_model", "heuristic")),
        elapsed_ms=float(meta.get("elapsed_ms", 0.0)),
        fallback_used=bool(meta.get("fallback_used", False)),
        blackout_lifted=bool(meta.get("blackout_lifted", False)),
    )


@router.get(
    "/earnings/signals",
    response_model=list[EarningsDriftSignalResponse],
    summary="Post-announcement earnings surprise and drift signals (WP-52)",
    operation_id="getEarningsSignals",
    tags=["earnings"],
)
def get_earnings_signals(
    symbol: str | None = None,
    eligible_only: bool = False,
    window_days: int | None = Query(default=None, ge=0, le=30),
    session: Session = Depends(get_session),
) -> list[EarningsDriftSignalResponse]:
    """Retrieve active post-announcement earnings surprise and PEAD drift signals."""
    if window_days is not None:
        drift_window = window_days
    else:
        w_row = session.get(ConfigRegistry, "strategy.earnings_drift.window_days")
        drift_window = int(w_row.value) if w_row and w_row.value is not None else 5

    p_row = session.get(ConfigRegistry, "strategy.earnings_drift.min_pat_growth_pct")
    min_pat = float(p_row.value) if p_row and p_row.value is not None else 10.0

    s_row = session.get(ConfigRegistry, "strategy.earnings_drift.min_surprise_score")
    min_score = float(s_row.value) if s_row and s_row.value is not None else 0.25

    now_ist = utcnow().astimezone(IST)
    symbols = [symbol.upper()] if symbol else None
    signals_map = load_recent_earnings_signals(
        session,
        symbols=symbols,
        as_of=now_ist.date(),
        drift_window_days=drift_window,
        min_pat_growth_pct=min_pat,
        min_surprise_score=min_score,
    )

    # Deduplicate alias mirror unless symbol was explicitly requested
    seen_ids: set[tuple[str, str]] = set()
    results: list[EarningsDriftSignalResponse] = []
    for sym, snap in sorted(signals_map.items()):
        if symbol is None and sym == "TATAMOTORS" and "TMPV" in signals_map:
            continue
        key = (snap.symbol, snap.fiscal_quarter)
        if key in seen_ids and symbol is None:
            continue
        seen_ids.add(key)
        if eligible_only and not snap.drift_eligible:
            continue
        results.append(EarningsDriftSignalResponse(**snap.to_dict()))
    return results


MAX_API_BACKTEST_DAYS = 60
_DEFAULT_ARCHIVE_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "archive"


@router.get(
    "/backtest/runs",
    response_model=list[BacktestSummaryResponse],
    summary="List all historical backtest simulation runs and walk-forward evaluations",
    operation_id="getBacktestRuns",
    tags=["backtest"],
)
def get_backtest_runs(
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[BacktestSummaryResponse]:
    rows = list_backtest_runs(session, limit=limit)
    return [BacktestSummaryResponse(**row) for row in rows]


@router.post(
    "/backtest/runs",
    response_model=BacktestSummaryResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_admin)],
    summary="Trigger a new backtest simulation run with custom parameters",
    operation_id="triggerBacktestRun",
    tags=["backtest"],
)
def trigger_backtest_run(
    payload: BacktestRunRequest,
    session: Session = Depends(get_session),
) -> BacktestSummaryResponse:
    if payload.date_from > payload.date_to:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="date_from must be on or before date_to",
        )
    window_days = (payload.date_to - payload.date_from).days
    if window_days > MAX_API_BACKTEST_DAYS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"API backtest window ({window_days} days) exceeds {MAX_API_BACKTEST_DAYS} days; "
                "run multi-month/2-year simulations offline via scripts/run_backtest.py --save-db"
            ),
        )

    symbols_tuple = (
        tuple(s.strip().upper() for s in payload.symbols if s.strip())
        if payload.symbols
        else None
    )

    bar_source = None
    warmup_bars = None
    if _DEFAULT_ARCHIVE_DIR.exists():
        bar_source, warmup_bars = load_bars_from_parquet(
            _DEFAULT_ARCHIVE_DIR,
            payload.date_from,
            payload.date_to,
            symbols=symbols_tuple,
        )

    if bar_source is None or len(bar_source) == 0:
        bar_source, warmup_bars = load_bars_from_db(
            session,
            payload.date_from,
            payload.date_to,
            symbols=symbols_tuple,
        )

    if len(bar_source) == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=(
                f"No historical bars available for {payload.date_from} to {payload.date_to}. "
                "Backfill candles_5m or Parquet archive first."
            ),
        )

    bt_config = BacktestConfig(
        name=payload.name,
        strategy=payload.strategy,
        date_from=payload.date_from,
        date_to=payload.date_to,
        initial_capital_paise=payload.initial_capital_paise,
        slippage_bps=Decimal(str(payload.slippage_bps)),
        use_news_filter=payload.use_news_filter,
        symbols=symbols_tuple,
    )
    engine = BacktestEngine()
    result = engine.run(bt_config, bar_source, warmup_bars=warmup_bars)
    save_backtest_run(session, result)
    session.commit()
    return BacktestSummaryResponse(**result.summary.to_dict())


@router.get(
    "/backtest/runs/{run_id}",
    response_model=BacktestDetailResponse,
    summary="Retrieve comprehensive backtest results (equity curve, Monte Carlo, trade logs)",
    operation_id="getBacktestDetail",
    tags=["backtest"],
)
def get_backtest_detail(
    run_id: str,
    session: Session = Depends(get_session),
) -> BacktestDetailResponse:
    detail = get_backtest_run_detail(session, run_id)
    if detail is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Backtest run {run_id!r} not found",
        )
    return BacktestDetailResponse(**detail)


@router.get(
    "/burnin/report",
    response_model=BurnInReportResponse,
    summary="Read-only burn-in monitoring & weekly review report (WP-70)",
    operation_id="getBurnInReport",
    tags=["system"],
)
def get_burnin_report(
    profile_id: str = "default",
    days: int = Query(default=7, ge=1, le=90),
    since: date | None = None,
    until: date | None = None,
    session: Session = Depends(get_session),
) -> BurnInReportResponse:
    """Return read-only operational reliability, quota, and execution quality metrics."""
    eff_until = until or now_ist().date()
    eff_since = since or (eff_until - timedelta(days=max(1, days) - 1))
    if eff_since > eff_until:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"since ({eff_since}) must be on or before until ({eff_until})",
        )
    if (eff_until - eff_since).days + 1 > 90:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Date range cannot exceed 90 days",
        )
    report = build_burnin_report(
        session,
        profile_id=profile_id,
        since=eff_since,
        until=eff_until,
        days=days,
    )
    return BurnInReportResponse(**report)








