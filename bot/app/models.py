"""WP-10: database schema v1.

Conventions (docs/STATUS.md section 11):
- Money is integer paise (BigInteger); prices are Numeric(12, 2) - never floats.
- Every timestamp is timezone-aware and stored in UTC.
- Every tunable value lives in config_registry; every change is written to audit_log.
"""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Stable constraint names so Alembic autogenerate diffs stay clean on Postgres.
NAMING = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# JSONB on Postgres, plain JSON elsewhere (SQLite in tests).
JsonType = JSON().with_variant(JSONB(), "postgresql")
# BIGSERIAL on Postgres; SQLite only autoincrements INTEGER PRIMARY KEY.
BigId = BigInteger().with_variant(Integer(), "sqlite")
Price = Numeric(12, 2)


def utcnow() -> datetime:
    return datetime.now(UTC)


def TsCol(**kw: Any) -> Any:  # noqa: N802 - reads like a type in model definitions
    return mapped_column(DateTime(timezone=True), **kw)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING)


# --------------------------------------------------------------------------- market data


class Tick(Base):
    """One quote snapshot per symbol per tick run (about 50 x 375 rows per trading day)."""

    __tablename__ = "ticks"

    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[datetime] = TsCol(primary_key=True)
    ltp: Mapped[Decimal] = mapped_column(Price)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)
    source: Mapped[str] = mapped_column(String(16), default="upstox")


class _CandleMixin:
    symbol: Mapped[str] = mapped_column(String(32), primary_key=True)
    ts: Mapped[datetime] = TsCol(primary_key=True)  # bar open time
    open: Mapped[Decimal] = mapped_column(Price)
    high: Mapped[Decimal] = mapped_column(Price)
    low: Mapped[Decimal] = mapped_column(Price)
    close: Mapped[Decimal] = mapped_column(Price)
    volume: Mapped[int] = mapped_column(BigInteger, default=0)


class Candle1m(_CandleMixin, Base):
    __tablename__ = "candles_1m"


class Candle5m(_CandleMixin, Base):
    __tablename__ = "candles_5m"


# --------------------------------------------------------------------------- trading ledger


class Profile(Base):
    """Trading profile (paper portfolio or live staging account)."""

    __tablename__ = "profiles"
    __table_args__ = (
        CheckConstraint("mode IN ('PAPER', 'LIVE')", name="mode"),
    )

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(64))
    starting_capital_paise: Mapped[int] = mapped_column(BigInteger)
    mode: Mapped[str] = mapped_column(String(8), default="PAPER")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = TsCol(default=utcnow)


class Order(Base):
    __tablename__ = "orders"
    __table_args__ = (
        CheckConstraint("side IN ('BUY', 'SELL')", name="side"),
        CheckConstraint("order_type IN ('LIMIT', 'MARKET', 'STOP_LOSS')", name="order_type"),
        CheckConstraint(
            "status IN ('PENDING', 'FILLED', 'CANCELLED', 'REJECTED')", name="status"
        ),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("horizon IN ('INTRADAY', 'SWING')", name="horizon"),
        Index("ix_orders_status_placed_at", "status", "placed_at"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("profiles.id"), default="default", index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(4))
    order_type: Mapped[str] = mapped_column(String(12))
    quantity: Mapped[int] = mapped_column(Integer)
    price: Mapped[Decimal] = mapped_column(Price)
    trigger_price: Mapped[Decimal | None] = mapped_column(Price)
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    strategy: Mapped[str] = mapped_column(String(64))
    horizon: Mapped[str] = mapped_column(String(12), default="INTRADAY")
    mode: Mapped[str] = mapped_column(String(8), default="PAPER")
    placed_at: Mapped[datetime] = TsCol(default=utcnow)
    filled_at: Mapped[datetime | None] = TsCol()
    filled_price: Mapped[Decimal | None] = mapped_column(Price)
    slippage_bps: Mapped[Decimal | None] = mapped_column(Numeric(8, 2))
    fees_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    position_id: Mapped[str | None] = mapped_column(ForeignKey("positions.id"))
    reject_reason: Mapped[str | None] = mapped_column(Text)


class Position(Base):
    """Open positions. A position row is deleted-by-close: closing moves it to trades."""

    __tablename__ = "positions"
    __table_args__ = (
        CheckConstraint("side IN ('BUY', 'SELL')", name="side"),
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("horizon IN ('INTRADAY', 'SWING')", name="horizon"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("profiles.id"), default="default", index=True
    )
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(Integer)
    entry_price: Mapped[Decimal] = mapped_column(Price)
    stop_loss: Mapped[Decimal] = mapped_column(Price)
    target: Mapped[Decimal] = mapped_column(Price)
    strategy: Mapped[str] = mapped_column(String(64))
    horizon: Mapped[str] = mapped_column(String(12), default="INTRADAY")
    mode: Mapped[str] = mapped_column(String(8), default="PAPER")
    opened_at: Mapped[datetime] = TsCol(default=utcnow)


class Trade(Base):
    """Closed round trips (contract model: ClosedPosition)."""

    __tablename__ = "trades"
    __table_args__ = (
        CheckConstraint("side IN ('BUY', 'SELL')", name="side"),
        CheckConstraint("horizon IN ('INTRADAY', 'SWING')", name="horizon"),
        CheckConstraint(
            "exit_reason IN ("
            "'TARGET_HIT', 'STOP_LOSS', 'MANUAL_SQUAREOFF', "
            "'EOD_SQUAREOFF', 'TIME_STOP', 'MAX_HOLD'"
            ")",
            name="exit_reason",
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("profiles.id"), default="default", index=True
    )
    position_id: Mapped[str] = mapped_column(String(40), index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    side: Mapped[str] = mapped_column(String(4))
    quantity: Mapped[int] = mapped_column(Integer)
    entry_price: Mapped[Decimal] = mapped_column(Price)
    exit_price: Mapped[Decimal] = mapped_column(Price)
    realized_pnl_paise: Mapped[int] = mapped_column(BigInteger)
    fees_paise: Mapped[int] = mapped_column(BigInteger, default=0)
    r_multiple: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    strategy: Mapped[str] = mapped_column(String(64))
    horizon: Mapped[str] = mapped_column(String(12), default="INTRADAY")
    mode: Mapped[str] = mapped_column(String(8), default="PAPER")
    exit_reason: Mapped[str] = mapped_column(String(20))
    opened_at: Mapped[datetime] = TsCol()
    closed_at: Mapped[datetime] = TsCol(default=utcnow, index=True)


# --------------------------------------------------------------------------- control plane


class ConfigRegistry(Base):
    """Every tunable value: schema (type/min/max/unit), default, current value and version."""

    __tablename__ = "config_registry"
    __table_args__ = (
        CheckConstraint("type IN ('number', 'string', 'boolean', 'select')", name="type"),
        CheckConstraint("level IN ('normal', 'sensitive')", name="level"),
    )

    key: Mapped[str] = mapped_column(String(128), primary_key=True)
    label: Mapped[str] = mapped_column(String(128))
    group: Mapped[str] = mapped_column("group_name", String(32), index=True)
    type: Mapped[str] = mapped_column(String(8))
    unit: Mapped[str | None] = mapped_column(String(32))
    default: Mapped[Any] = mapped_column("default_value", JsonType)
    value: Mapped[Any] = mapped_column(JsonType)
    min: Mapped[float | None] = mapped_column("min_value", Numeric(18, 6, asdecimal=False))
    max: Mapped[float | None] = mapped_column("max_value", Numeric(18, 6, asdecimal=False))
    # Slider increment for number keys; a whole-number step (1) marks an integer key.
    step: Mapped[float | None] = mapped_column("step_value", Numeric(18, 6, asdecimal=False))
    options: Mapped[list | None] = mapped_column(JsonType)  # allowed values for type=select
    level: Mapped[str] = mapped_column(String(10), default="normal")
    description: Mapped[str] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = TsCol(default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(64), default="seed")


class ConfigChangeRequest(Base):
    """Pending change to a sensitive key; applied only after Telegram confirmation (WP-13)."""

    __tablename__ = "config_change_requests"
    __table_args__ = (
        CheckConstraint(
            "status IN ('PENDING', 'APPLIED', 'REJECTED', 'EXPIRED', 'SUPERSEDED')", name="status"
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    key: Mapped[str] = mapped_column(ForeignKey("config_registry.key"), index=True)
    new_value: Mapped[Any] = mapped_column(JsonType)
    base_version: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str | None] = mapped_column(Text)
    requested_by: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(12), default="PENDING")
    created_at: Mapped[datetime] = TsCol(default=utcnow)
    expires_at: Mapped[datetime] = TsCol()
    resolved_at: Mapped[datetime | None] = TsCol()
    resolved_by: Mapped[str | None] = mapped_column(String(64))


class AuditLog(Base):
    """Append-only record of every control action (config edits, kill/resume, arm/disarm)."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    ts: Mapped[datetime] = TsCol(default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(64))  # web:admin, telegram:<user_id>, system
    action: Mapped[str] = mapped_column(String(64), index=True)  # e.g. config.update
    target: Mapped[str | None] = mapped_column(String(128))
    before: Mapped[Any | None] = mapped_column(JsonType)
    after: Mapped[Any | None] = mapped_column(JsonType)
    detail: Mapped[str | None] = mapped_column(Text)


class SystemState(Base):
    """Single-row table (id=1) holding bot mode and the kill-switch state."""

    __tablename__ = "system_state"
    __table_args__ = (
        CheckConstraint("id = 1", name="singleton"),
        CheckConstraint("mode IN ('PAPER', 'LIVE')", name="mode"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    mode: Mapped[str] = mapped_column(String(8), default="PAPER")
    halted: Mapped[bool] = mapped_column(Boolean, default=False)
    halted_reason: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = TsCol(default=utcnow)


class TickRun(Base):
    """One row per cron-triggered tick; feeds /system/status (owner of the loop: WP-12)."""

    __tablename__ = "tick_runs"
    __table_args__ = (
        CheckConstraint("status IN ('RUNNING', 'OK', 'SKIPPED', 'FAILED')", name="status"),
    )

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = TsCol(default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = TsCol()
    status: Mapped[str] = mapped_column(String(8), default="RUNNING")
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    rss_mb: Mapped[int | None] = mapped_column(Integer)
    cold_start: Mapped[bool | None] = mapped_column(Boolean)
    error: Mapped[str | None] = mapped_column(Text)


class PaperAccountState(Base):
    """Opaque engine source-of-truth snapshot per trading profile (WP-22b)."""

    __tablename__ = "paper_account_state"

    profile_id: Mapped[str] = mapped_column(
        ForeignKey("profiles.id"), primary_key=True
    )
    snapshot: Mapped[Any] = mapped_column(JsonType)
    updated_at: Mapped[datetime] = TsCol(default=utcnow, onupdate=utcnow)


class DecisionJournal(Base):
    """Autonomous trade decision audit journal (contract: DecisionJournalEntry)."""

    __tablename__ = "decision_journal"
    __table_args__ = (
        CheckConstraint(
            "action IN ('ENTER_LONG', 'EXIT_SQUAREOFF', 'SKIP_ENTRY')", name="action"
        ),
        CheckConstraint(
            "risk_gate_result IN ('PASSED', 'BLOCKED')", name="risk_gate_result"
        ),
        Index("ix_decision_journal_ts_symbol", "ts", "symbol"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    ts: Mapped[datetime] = TsCol(default=utcnow, index=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    strategy: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(20))
    risk_gate_result: Mapped[str] = mapped_column(String(10))
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 2))
    llm_reasoning: Mapped[str] = mapped_column(Text)
    profile_id: Mapped[str] = mapped_column(
        ForeignKey("profiles.id"), default="default", index=True
    )


# --------------------------------------------------------------------------- llm gateway


class LLMCall(Base):
    """Audit log of every LLM request across providers, latencies, tokens and quota."""

    __tablename__ = "llm_calls"
    __table_args__ = (
        CheckConstraint(
            "status IN ('SUCCESS', 'FAILED', 'CACHE_HIT', 'QUOTA_EXCEEDED')", name="status"
        ),
        Index("ix_llm_calls_created_at_status", "created_at", "status"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    prompt_name: Mapped[str] = mapped_column(String(64), index=True)
    prompt_version: Mapped[str] = mapped_column(String(16), default="v1")
    provider: Mapped[str] = mapped_column(String(32), index=True)
    model: Mapped[str] = mapped_column(String(64))
    prompt_hash: Mapped[str] = mapped_column(String(64), index=True)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    latency_ms: Mapped[int] = mapped_column(Integer, default=0)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(8, 6), default=Decimal("0.0"))
    status: Mapped[str] = mapped_column(String(16))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = TsCol(default=utcnow, index=True)


class LLMCache(Base):
    """Content-hash keyed response cache to eliminate redundant LLM calls and preserve quota."""

    __tablename__ = "llm_cache"

    prompt_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    prompt_name: Mapped[str] = mapped_column(String(64), index=True)
    provider: Mapped[str] = mapped_column(String(32))
    model: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[str] = mapped_column(Text)
    tokens: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = TsCol(default=utcnow)
    expires_at: Mapped[datetime | None] = TsCol(index=True)


# ---------------------------------------------------------------------- news & social (WP-41)


class NewsItem(Base):
    """Raw and processed financial news items with point-in-time timestamps (WP-41)."""

    __tablename__ = "news_items"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(512))
    summary: Mapped[str | None] = mapped_column(Text)
    content: Mapped[str | None] = mapped_column(Text)
    url: Mapped[str | None] = mapped_column(String(1024))
    url_hash: Mapped[str | None] = mapped_column(String(64), index=True)
    source: Mapped[str] = mapped_column(String(64), index=True)
    published_at: Mapped[datetime] = TsCol(index=True)
    fetched_at: Mapped[datetime] = TsCol(index=True)
    primary_ticker: Mapped[str | None] = mapped_column(String(32), index=True)
    tickers: Mapped[Any] = mapped_column(JsonType)
    is_relevant: Mapped[bool] = mapped_column(Boolean, default=True)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[str | None] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(32), default="BUSINESS_NEWS")
    created_at: Mapped[datetime] = TsCol(default=utcnow)


class NewsScore(Base):
    """LLM scored sentiment and event classification per ticker (WP-42, linked to news_items)."""

    __tablename__ = "news_scores"
    __table_args__ = (
        CheckConstraint(
            "sentiment_label IN ('BULLISH', 'BEARISH', 'NEUTRAL')",
            name="ck_news_scores_sentiment_label",
        ),
        CheckConstraint(
            "materiality IN ('LOW', 'MEDIUM', 'HIGH')",
            name="ck_news_scores_materiality",
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    news_id: Mapped[str] = mapped_column(String(40), index=True)
    ticker: Mapped[str] = mapped_column(String(32), index=True)
    sentiment_score: Mapped[Decimal] = mapped_column(Numeric(4, 2))
    sentiment_label: Mapped[str] = mapped_column(String(16))
    materiality: Mapped[str] = mapped_column(String(16))
    event_type: Mapped[str] = mapped_column(String(32))
    horizon: Mapped[str] = mapped_column(String(16), default="INTRADAY")
    confidence: Mapped[Decimal] = mapped_column(Numeric(4, 2))
    rationale: Mapped[str] = mapped_column(Text)
    source_reliability: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), default=Decimal("0.80")
    )
    created_at: Mapped[datetime] = TsCol(default=utcnow)


# ---------------------------------------------------------------------- earnings (WP-50)


class EarningsEvent(Base):
    """Corporate quarterly earnings calendar, results, and blackout windows (WP-50)."""

    __tablename__ = "earnings_events"
    __table_args__ = (
        CheckConstraint(
            "status IN ('UPCOMING', 'ANNOUNCED', 'BLACKOUT_ACTIVE')",
            name="ck_earnings_events_status",
        ),
        UniqueConstraint(
            "symbol", "fiscal_quarter", name="uq_earnings_events_symbol_fiscal_quarter"
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    company_name: Mapped[str] = mapped_column(String(256))
    announcement_date: Mapped[date] = mapped_column(Date, index=True)
    fiscal_quarter: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(32), default="UPCOMING")
    blackout_active: Mapped[bool] = mapped_column(Boolean, default=False)
    blackout_start: Mapped[datetime | None] = TsCol(nullable=True)
    blackout_end: Mapped[datetime | None] = TsCol(nullable=True)
    consensus_eps: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    actual_eps: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    surprise_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    post_earnings_move_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    llm_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    source: Mapped[str] = mapped_column(String(64), default="EXCHANGE_FILING")
    raw_announcement_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = TsCol(default=utcnow)
    updated_at: Mapped[datetime] = TsCol(default=utcnow)


# ---------------------------------------------------------------------- earnings reports (WP-51)


class EarningsReport(Base):
    """Detailed quarterly corporate financial statements and extracted metrics (WP-51)."""

    __tablename__ = "earnings_reports"
    __table_args__ = (
        CheckConstraint(
            "headline_surprise IN ('POSITIVE', 'NEUTRAL', 'NEGATIVE')",
            name="ck_earnings_reports_headline_surprise",
        ),
        UniqueConstraint(
            "symbol", "fiscal_quarter", name="uq_earnings_reports_symbol_fiscal_quarter"
        ),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    event_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    symbol: Mapped[str] = mapped_column(String(32), index=True)
    fiscal_quarter: Mapped[str] = mapped_column(String(32))
    report_date: Mapped[date] = mapped_column(Date, index=True)
    revenue_cr: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    ebitda_cr: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    pat_cr: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    ebitda_margin_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    yoy_revenue_growth_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    yoy_pat_growth_pct: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    qoq_revenue_growth_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    qoq_pat_growth_pct: Mapped[Decimal | None] = mapped_column(Numeric(6, 2), nullable=True)
    eps: Mapped[Decimal | None] = mapped_column(Numeric(8, 2), nullable=True)
    headline_surprise: Mapped[str] = mapped_column(String(16), default="NEUTRAL")
    guidance_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    one_offs: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    raw_text_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    source_type: Mapped[str] = mapped_column(String(32), default="EXCHANGE_FILING")
    extraction_model: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = TsCol(default=utcnow)
    updated_at: Mapped[datetime] = TsCol(default=utcnow)


# ---------------------------------------------------------------------- backtest (WP-80)


class BacktestRun(Base):
    """Persisted backtest simulation run summary, curves, and feature diagnostics (WP-80)."""

    __tablename__ = "backtest_runs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    strategy: Mapped[str] = mapped_column(String(64), index=True)
    date_from: Mapped[date] = mapped_column(Date)
    date_to: Mapped[date] = mapped_column(Date)
    initial_capital_paise: Mapped[int] = mapped_column(BigInteger)
    final_equity_paise: Mapped[int] = mapped_column(BigInteger)
    total_pnl_paise: Mapped[int] = mapped_column(BigInteger)
    cagr_pct: Mapped[float] = mapped_column(Float)
    sharpe_ratio: Mapped[float] = mapped_column(Float)
    sortino_ratio: Mapped[float] = mapped_column(Float)
    max_drawdown_pct: Mapped[float] = mapped_column(Float)
    profit_factor: Mapped[float] = mapped_column(Float)
    win_rate_pct: Mapped[float] = mapped_column(Float)
    total_trades: Mapped[int] = mapped_column(Integer)
    winning_trades: Mapped[int] = mapped_column(Integer)
    losing_trades: Mapped[int] = mapped_column(Integer)
    expectancy_r: Mapped[float] = mapped_column(Float)
    slippage_bps: Mapped[float] = mapped_column(Float)
    taxes_and_charges_paise: Mapped[int] = mapped_column(BigInteger)
    gates_passed: Mapped[bool] = mapped_column(Boolean, default=False)
    detail_json: Mapped[Any] = mapped_column(JsonType)
    analysis_json: Mapped[Any | None] = mapped_column(JsonType, nullable=True)
    created_at: Mapped[datetime] = TsCol(default=utcnow, index=True)



