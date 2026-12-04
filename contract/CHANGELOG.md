# Contract Changelog

All notable changes to the Project Vantage OpenAPI contract will be documented in this file.
Contract changes follow semantic versioning and require approval from both Bot and Web owners.

## [v0.10.15] - 2026-12-04
### Added
- **WP-70 Burn-In Monitoring & Weekly Review:** Added read-only `GET /api/v1/burnin/report` (`profile_id`, `days`, `since`, `until` query parameters; `422` when `since > until`) returning `BurnInReportResponse` (`operational`, `quotas`, `trading`, and M1 readiness `checks`).

## [v0.10.14] - 2026-12-03
### Changed
- **WP-63 Security Hardening:** Required `adminBearer` authentication (`require_admin`) and added `401` responses on `POST /api/v1/news/fetch`, `POST /api/v1/news/score`, `POST /api/v1/earnings/detect`, and `POST /api/v1/earnings/extract`.
- Bounded `EarningsExtractRequest` payload sizes (`text <= 500KB`, `pdf_base64 <= 4MB`, `xbrl_xml <= 1MB`) and added API security response headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`).
- **WP-60 Web Metadata Closeout:** Synchronized `execution.order_type` (`select`), `llm.provider_priority` (`normal`), and `llm.gemini_model` (`normal`) in `web/src/mocks/fixtures.ts` to match `bot/app/config_seed.py`.

## [v0.10.13] - 2026-11-30
### Added
- Implemented WP-80 Backtest Engine backend (`bot/app/backtest/`), Postgres `backtest_runs` table (Alembic `0011`), CLI `scripts/run_backtest.py`, and endpoints `GET /api/v1/backtest/runs`, `POST /api/v1/backtest/runs` (`adminBearer`, 60-day synchronous window cap, `400`/`401`/`422`), and `GET /api/v1/backtest/runs/{id}`.
- Added optional `initial_capital_paise` and `symbols` fields plus `strategy` enum (`all`, `trend_breakout`, `mean_reversion`, `earnings_drift`) on `POST /api/v1/backtest/runs`.
- Expanded `BacktestTrade.exit_reason` enum with live paper `ExitReason` values (`TARGET_HIT`, `STOP_LOSS`, `MANUAL_SQUAREOFF`, `EOD_SQUAREOFF`, `TIME_STOP`, `MAX_HOLD`) alongside existing mock labels.
- Wired `web/src/views/BacktestView.tsx`, `web/src/api/client.ts`, and `web/src/App.tsx` for dynamic live backtest display and authenticated execution.

## [v0.10.12] - 2026-11-25
### Added
- `GET /api/v1/earnings/signals` - retrieve active post-announcement earnings surprise and Post-Announcement Earnings Drift (PEAD) signals (`symbol`, `eligible_only`, `window_days` filters).
- Schema `EarningsDriftSignalResponse`.
- Configuration keys for WP-52 Post-Earnings Drift (PEAD) & Negative Surprise Blackout:
  - `strategy.fusion.veto_on_negative_earnings` (boolean, default true)
  - `strategy.earnings_drift.enabled` (boolean, default true)
  - `strategy.earnings_drift.window_days` (number, default 5)
  - `strategy.earnings_drift.min_pat_growth_pct` (number, default 10.0)
  - `strategy.earnings_drift.min_surprise_score` (number, default 0.25)
  - `strategy.earnings_drift.volume_multiplier` (number, default 1.3)
  - `universe.post_earnings_negative_blackout_days` (number, default 1)
- Synchronized `web/src/mocks/fixtures.ts` with all 7 new config keys.

## [v0.10.11] - 2026-11-22
### Added
- `GET /api/v1/earnings/reports` - list quarterly corporate financial reports and extracted fundamentals (revenue, EBITDA, PAT, margins, YoY/QoQ).
- `GET /api/v1/earnings/reports/{symbol}` - historical quarterly financial statement records for a specific NIFTY 50 ticker.
- `POST /api/v1/earnings/extract` - forensic financial statement extraction from text disclosures, stream-capped PDF bytes, or MCA/SEBI Ind-AS XBRL/XML filings.
- Schemas `EarningsReport`, `EarningsExtractRequest`, and `EarningsExtractResponse`.
- Pure-Python streaming PDF text extractor with 2 MB memory cap complying with Railway Serverless <= 250 MB RSS budget.
- Automatic Gate RC-09 blackout lifting and EPS surprise calculation when quarterly financial statements are extracted and saved.

## [v0.10.10] - 2026-11-21
### Added
- `POST /api/v1/earnings/detect` - automated/manual scanning of corporate news and exchange filings to detect scheduled board meetings and declared quarterly results.
- Schema `EarningsDetectionResponse` (`detected_count`, `events`).
- Active Gate RC-09 blackout calendar wiring into tick engine `POST /api/v1/tick`, `VantageStrategyV1`, and `RiskEngine` metrics.

## [v0.10.9] - 2026-11-21
### Added
- Configuration keys for Gate RC-10 News-Shock Breaker and Signal Fusion v2:
  - `risk.news_shock_window_sec` (number, default 1800s / 30m): adverse high-materiality news lookback window freezing new long entries on affected ticker.
  - `risk.news_shock_min_materiality` (number, default 0.70): minimum materiality threshold required to trigger Gate RC-10 breaker.
  - `strategy.fusion.enabled` (boolean, default true): toggle Signal Fusion v2 multi-family agreement engine.
  - `strategy.fusion.news_lookback_hours` (number, default 24h): lookback window for news sentiment fusion with technical trade setups.
  - `strategy.fusion.min_agreement_families` (number, default 2): minimum independent confirming signal families required to approve a trade candidate.
  - `strategy.fusion.news_sentiment_threshold` (number, default 0.20): minimum polarity score for news to qualify as independent confirmation.
  - `strategy.fusion.veto_on_negative_news` (boolean, default true): veto long entries on conflicting adverse news.
- Synchronized mock config registry in `web/src/mocks/fixtures.ts` with 100% parity across all 35 config entries (including LLM gateway knobs: `llm.daily_call_cap`, `llm.provider_priority`, `llm.gemini_model`, `llm.cache_enabled`, `llm.temperature`).

## [v0.10.8] - 2026-11-21
### Added
- Configuration key `llm.gemini_model` (string, default `gemini-2.0-flash`) allowing runtime selection of Google Gemini model for structured analysis and news scoring.
### Changed
- Upgraded default primary LLM provider model from `gemini-2.0-flash-lite` to `gemini-2.0-flash` for higher-fidelity reasoning, nuanced financial polarity scoring, and stricter JSON adherence under the 1,500 RPD / 15 RPM free tier.

## [v0.10.7] - 2026-11-21
### Added
- `POST /api/v1/news/score` - manually trigger batched LLM scoring across pending unscored news items with configurable `limit` (default 45) and `batch_size` (default 15).
- Schema `NewsScoreResponse` (`items_evaluated`, `items_scored`, `scores_created`, `batches_executed`, `llm_calls`, `quota_exceeded`, `errors`).

## [v0.10.6] - 2026-11-20
### Added
- Configuration keys for Trend Breakout strategy engine:
  - `strategy.trend_breakout.opening_filter_mins` (number, default 30): suppress new breakout entries during opening volatility window (09:15-09:45 IST).
  - `strategy.trend_breakout.min_stop_pct` (number, default 1.0): minimum stop loss distance as a percentage of entry price to protect against tight morning noise stop-outs.

## [v0.10.5] - 2026-11-19
### Changed
- `GET /api/v1/portfolio/summary`: added `peak_equity_paise` (integer paise) to schema `PortfolioSummary` to expose all-time high / peak portfolio equity for accurate dashboard ATH reporting.

## [v0.10.4] - 2026-11-19
### Added
- `GET /api/v1/charts/candles` - OHLCV chart series (`1m`, `5m`, `15m`, `1D`) for any NIFTY 50 symbol combining Neon `candles_5m` history with a 60s cached single-symbol live intraday merge plus `IndicatorCalculator` readouts.
- Schemas `ChartCandle`, `ChartIndicators`, and `ChartCandlesResponse`.

## [v0.10.3] - 2026-11-19
### Added
- `GET /api/v1/universe` - canonical 50-constituent NIFTY 50 trading universe with optional latest mark (`ltp` from `PaperAccountState.snapshot["last_close"]`) and session % change vs previous trading day close in `candles_5m` (`change_pct`), plus `last_updated`.
- Schema `UniverseSymbol` (`symbol`, `name`, `sector`, `ltp`, `change_pct`, `last_updated`).

## [v0.10.2] - 2026-11-19
### Added
- `POST /api/v1/tick` - internal HMAC-signed scheduler endpoint invoked by the Cloudflare Worker (`X-Tick-Timestamp`, `X-Tick-Signature` headers); never called by the web app. Returns `TickResponse` (`200` for `OK` | `SKIPPED` | `FAILED`), `401` on bad or stale signature, or `503` when `TICK_HMAC_SECRET` / `UPSTOX_ANALYTICS_TOKEN` is unconfigured.
- Schema `TickResponse` (`status`, `reason`, `latency_ms`, `profiles`, `bars_processed`, `cold_start`).

## [v0.10.1] - 2026-11-18
### Added
- `POST /api/v1/auth/verify` - lightweight admin Bearer credential check (`require_admin`) for web Operator Unlock without mutating state (returns `200`, `401`, `429`, or `503`).

## [v0.10.0] - 2026-11-11
### Added
- Multi-profile and horizon architecture (Alembic 0002 / WP-01 outcomes):
  - `GET /api/v1/profiles` - list paper profiles and staged live portfolios.
  - `profile_id` query selector parameter on `/portfolio/summary`, `/positions`, `/orders`, and `/trades/history`.
  - Schema `Profile` (`id`, `name`, `starting_capital_paise`, `mode`, `is_active`, `description`, `created_at`).
  - Added `profile_id` and `horizon` (`INTRADAY` | `SWING`) fields to `Position`, `Order`, and `ClosedPosition` schemas.
  - Expanded `ClosedPosition.exit_reason` enum with `TIME_STOP` and `MAX_HOLD`.
  - Added 5 new configuration registry keys:
    - `swing.enabled` (boolean, default false)
    - `swing.max_hold_days` (number, default 10, max 10)
    - `intraday.squareoff_time` (string, default "15:10" IST)
    - `intraday.carry_to_swing_enabled` (boolean, default false)
    - `strategy.decision_timeframe` (select, options: ["1m", "5m"], default "5m")

## [v0.9.0] - 2026-11-09 (proposed by Utkrist; needs Shaan's approval on the PR)
### Added
- Telegram Bot Webhook & Alert endpoints (WP-13):
  - `POST /api/v1/telegram/webhook` - incoming webhook dispatcher with `X-Telegram-Bot-Api-Secret-Token` validation and operator allowlist checks. Handlers for `/status`, `/kill`, `/resume`, `/pending`, `/confirm <id>`, and `/reject <id>`.
  - `POST /api/v1/telegram/alert` - admin-protected broadcast endpoint to notify operator channels.
- `PUT /api/v1/config/{key}` - versioned config update. Normal keys apply (200); sensitive keys open a change request that waits for Telegram confirmation (202, 10 min TTL). Returns 409 on a stale `expected_version`, 422 on validation failure.
- `GET /api/v1/audit` - append-only audit trail, filterable by `target`.
- `ConfigEntry.step` (slider increment; whole-number step = integer key) and `ConfigEntry.options` (allowed values for `select`). Both optional, so existing clients are unaffected.
- Models: `ConfigUpdateRequest`, `ConfigUpdateResponse`, `AuditLogEntry`.
- Security scheme `adminBearer` on write endpoints (operator password checked against `ADMIN_PASSWORD_HASH`).
### Changed
- `execution.order_type` is now `type: select` with `options: [LIMIT, MARKET]` in the seeded registry.

## [v0.8.0] - 2026-11-08
### Added
- Live Execution Gateway & Phase 9 safety endpoints:
  - `GET /api/v1/live/status` - Live gateway mode, IP heartbeat, order caps, and session state
  - `GET /api/v1/live/gates` - 10 Phase 9 Go-Live safety gates verification matrix
  - `POST /api/v1/live/token/request` - Initiate daily Upstox order-token OTP authorization flow
  - `POST /api/v1/live/token/verify` - Confirm 2FA OTP approval and activate daily token until 15:30 IST
  - `POST /api/v1/live/arm` - 3-step armed switch to enable Stage 1 Live Pilot with Telegram HMAC confirmation
  - `POST /api/v1/live/disarm` - Emergency disarm back to PAPER mode and purge unexecuted live orders
  - `GET /api/v1/live/reconciliation` - 3-way reconciliation between Bot State, Database Ledger, and Upstox Broker OMS
  - `POST /api/v1/live/reconcile` - Trigger immediate on-demand broker reconciliation audit
- Models: `LiveGatewayStatus`, `Phase9Gate`, `DailyTokenStatus`, `BrokerReconciliationRecord`, `LiveArmRequest`, `LiveArmResponse`, `ReconciliationSummary`

## [v0.7.0] - 2026-11-07
### Added
- Backtest engine endpoints: `GET /api/v1/backtest/runs`, `GET /api/v1/backtest/runs/{id}`, and `POST /api/v1/backtest/run`
- Backtest data models: `BacktestSummary`, `BacktestDetail`, `BacktestEquityPoint`, `MonthlyReturn`, `MonteCarloBand`, `BacktestTrade`, `ParameterSensitivity`
- Support for 2-year NIFTY 50 simulations, underwater drawdown analysis, Monte Carlo 1,000-iteration confidence intervals, parameter sensitivity sweeps, and institutional performance gates (Sharpe > 1.5, Max Drawdown < 12%, Profit Factor > 1.8)

## [v0.6.0] - 2026-11-07
### Added
- Real-time Server-Sent Events stream endpoint: `GET /api/v1/stream`
- Streaming event models: `StreamTickEvent`, `StreamQuoteEvent`, `StreamPortfolioEvent`, `StreamHealthEvent`, `BotActivityLog`
- Live tick latency tracking, market session phase countdowns, and real-time portfolio telemetry

## [v0.5.0] - 2026-11-07
### Added
- Earnings calendar endpoint: `GET /api/v1/earnings/calendar`
- Earnings blackouts endpoint: `GET /api/v1/earnings/blackouts`
- Models: `EarningsEvent`, `EarningsStatus` (`UPCOMING`, `ANNOUNCED`, `BLACKOUT_ACTIVE`)
- Support for pre-announcement blackout windows (T-1 gate RC-09), consensus vs actual EPS, surprise %, and post-earnings stock move metrics

## [v0.4.0] - 2026-11-07
### Added
- AI-scored news endpoint: `GET /api/v1/news`
- Autonomous decision journal endpoint: `GET /api/v1/journal/decisions`
- Models: `NewsItem`, `DecisionJournalEntry`
- Enums for news source (`NSE`, `Reuters`, `Bloomberg`), sentiment label (`BULLISH`, `BEARISH`, `NEUTRAL`), materiality (`LOW`, `MEDIUM`, `HIGH`), event type (`EARNINGS`, `CONTRACT_WIN`, `REGULATORY`, `MACRO`), decision action (`ENTER_LONG`, `EXIT_SQUAREOFF`, `SKIP_ENTRY`), and risk gate result (`PASSED`, `BLOCKED`)

## [v0.3.0] - 2026-11-07
### Added
- Risk metrics endpoint: `GET /api/v1/risk/metrics`
- Models: `RiskMetricsResponse`, `RiskGateCheck`, `SectorExposure`
- Circuit breaker drawdown limits, portfolio leverage, beta, and safety gate schemas

## [v0.2.0] - 2026-11-07
### Added
- Orders endpoint: `GET /api/v1/orders`
- Order cancellation: `POST /api/v1/orders/{order_id}/cancel`
- Position square-off: `POST /api/v1/positions/{position_id}/squareoff`
- Closed trade history & realized PnL: `GET /api/v1/trades/history`
- Models: `Order`, `ClosedPosition`, `OrderStatus`, `OrderType`, `ExitReason`

## [v0.1.0] - 2026-11-07
### Added
- Initial Contract v0 OpenAPI 3.1 specification.
- Health endpoint: `GET /api/v1/health`
- System status & quotas: `GET /api/v1/system/status`
- Configuration schema and registry: `GET /api/v1/config/schema`, `GET /api/v1/config`
- Portfolio summary: `GET /api/v1/portfolio/summary` (money in integer paise, currency INR)
- Positions list: `GET /api/v1/positions` (prices as decimal strings)
- Standard ErrorResponse model with `code`, `message`, and `request_id`.

