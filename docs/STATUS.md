# VANTAGE - PROJECT STATUS

> Paste this whole file at the start of every new Claude chat. Keep it under ~250 lines.
> Last updated by: <shaan | utkrist> (Claude) on <YYYY-MM-DD HH:MM IST>

## How Claude should use this file
1. Treat this file as the current truth about the project. Plan details live in the Master Plan PDF (WP IDs match).
2. Do not assume file contents. Ask for exact paths and line ranges; I will run the read via the filesystem MCP.
3. Edit only your owner's section (Bot = Shaan, Web = Utkrist). Shared sections: append, never rewrite.
4. At the end of a session, output a ready-to-paste patch for this file (changed sections only).
5. Never write secrets, tokens or keys here. Names of env vars only.

## 0. Snapshot (shared - update every session)
- Phase: 0 - Verify and bootstrap | Next milestone: M1 "Alpha" (target week 6)
- Overall health: AMBER - nothing built yet; accounts and Week-0 checks pending
- Bot mode: PAPER (live is locked until the Phase 9 gates pass; live code lives only in /gateway)
- URLs: bot API: (none yet) | web: https://project-vantage-mu.vercel.app | worker: (none yet)
- Last market-day tick OK: n/a | Missed ticks, last 5 trading days: n/a
- Free-tier meters (estimates): Render hrs 0/750 | Neon CU-h 0/100 | Neon storage 0/0.5 GB | LLM calls/day 0

## 1. Work packages (owner edits only own rows)
State: todo | doing | review | done | blocked

| WP | Title | Owner | State | Notes / PR |
|----|-------|-------|-------|------------|
| WP-00 | Accounts and secrets (GitHub, Render, Neon, Cloudflare, Vercel, Telegram, LLM keys, Upstox developer app + Analytics Token) | both | todo | do Upstox token first |
| WP-01 | Free-tier verification spike (Section 14 of plan) | shaan | todo | |
| WP-02 | Repo skeleton, CI, hello-world deploys | both | done | web live on Cloudflare Pages: https://project-vantage.pages.dev; bot deploy pending |
| WP-03 | Contract v0 (OpenAPI) + mock server | both | review | /contract/openapi.yaml drafted, mock fixtures and UI client integrated |
| WP-10 | DB schema v1 + migrations | shaan | todo | |
| WP-11 | Control plane, config registry, audit, auth | shaan | todo | |
| WP-12 | Tick framework, locks, calendar | shaan | todo | |
| WP-13 | Telegram skeleton (send, webhook, allowlist) | shaan | todo | |
| WP-14 | Design system + app shell | utkrist | done | Direction A tokens, AppHeader, NavigationBar, DenseTable, StatCard, PnlDisplay, Views merged |
| WP-15 | Overview + Health screens (mock data) | utkrist | done | Executive KPIs, IST Session Timeline, Quick Square-off, Free-Tier Quota Grid, and Live SSE Telemetry Stream (/api/v1/stream) v0.6.0 |
| WP-20 | Data adapter (Upstox Analytics Token), rate limits, expiry warning | shaan | todo | |
| WP-21 | Bars, indicators, NIFTY50 universe | shaan | todo | |
| WP-22 | Paper broker, fees, slippage, accounting | shaan | todo | |
| WP-23 | Strategy engine v1 + decision journal | shaan | todo | |
| WP-24 | Historical backfill + backtest data archive | shaan | todo | start early |
| WP-25 | Positions, Orders, PnL screens | utkrist | done | 4 sub-tabs (Positions, Working Orders, History, Closed Trades), square-off, flatten all, paper order modal & persistence merged |
| WP-26 | Charts + instrument detail | utkrist | done | TradingView lightweight-charts, 1m/5m/15m/1D, volume histogram, trade markers, indicator suite merged |
| WP-30 | Risk engine v1 + RiskApproval + tests | shaan | todo | |
| WP-31 | Trade alerts, digests, commands | shaan | todo | |
| WP-32 | Risk console screen | utkrist | done | Risk budget gauges, sector 30% concentration, 11 gates table, kill-switch drill merged |
| WP-33 | Strategy controls (schema-driven) | utkrist | done | SchemaField controls, human-friendly labels, key badges, category filtering, audit trail view, sensitive 2FA warnings merged |
| WP-40 | LLM gateway | shaan | todo | |
| WP-41 | News ingestion, dedupe, entity link, archive | shaan | todo | archive from day one |
| WP-42 | News scoring + event classification | shaan | todo | |
| WP-43 | Signal fusion v2 + news-shock breaker | shaan | todo | |
| WP-44 | Social sources (best effort) | shaan | todo | optional |
| WP-45 | News feed, signal explorer, decision journal screens | utkrist | done | AI-scored news feed with polarity gauge, entity badges, filters; decision journal with LLM chain-of-thought modal |
| WP-50 | Earnings calendar + announcement detection | shaan | todo | |
| WP-51 | Report fetch + extraction | shaan | todo | |
| WP-52 | Earnings signal + blackout rules | shaan | todo | |
| WP-53 | Earnings screens | utkrist | done | Corporate earnings calendar, T-1 pre-announcement blackout tracker (RC-09), EPS surprise history, LLM earnings analysis modal |
| WP-60 | Control coverage audit (every config key editable) | both | todo | |
| WP-61 | Free-tier quota meters | both | todo | |
| WP-62 | Failure drills + runbook | shaan | todo | |
| WP-63 | Security review | both | todo | |
| WP-64 | UI polish, accessibility, performance | utkrist | todo | |
| WP-70 | Burn-in monitoring + weekly review | both | todo | |
| WP-80 | Backtest harness (same code path) | shaan | todo | |
| WP-81 | Backtest data prep (2y NIFTY50, costs, adjustments) | shaan | todo | |
| WP-82 | Backtest runs + walk-forward + sensitivity | shaan | todo | |
| WP-83 | Backtest Lab screen + report | utkrist | done | Backtest Lab, Equity Curve vs NIFTY Benchmark, Underwater Drawdown, Monthly Heatmap, Monte Carlo 1000-run bands, Parameter Sensitivity & Trade Log (OpenAPI v0.7.0) |
| WP-84 | Go/no-go review document | both | todo | |
| WP-90 | Static IP solution (decide O-7, register with Upstox) | shaan | todo | |
| WP-91 | Daily Upstox order-token flow (request + phone approval + webhook) | shaan | todo | |
| WP-92 | Execution gateway + UpstoxBroker | shaan | todo | |
| WP-93 | Live safety layer (caps, kill switch, reconciliation) | shaan | todo | |
| WP-94 | Sandbox + shadow-mode testing | shaan | todo | |
| WP-95 | Live control screens | utkrist | todo | |
| WP-96 | Go-live review (gates in plan 15.5) | both | todo | |
| WP-97 | Staged live pilot | both | todo | |

## 2. BOT - owner: Shaan (updated by Shaan's Claude)
### Current focus
- (none yet)
### Done recently (last 5)
- (none yet)
### Next 3 actions
1. Create the Upstox developer app and generate the read-only Analytics Token (valid 1 year).
2. WP-00 accounts and secrets.
3. WP-01 verification spike.
### Known issues / tech debt
- (none yet)
### Key files to read first
- (repo not created yet)

## 3. WEB - owner: Utkrist (updated by Utkrist's Claude)
### Current focus
- WP-64: UI Polish, Accessibility, Contrast Tuning & Terminal Shortcuts
### Done recently (last 5)
- Completed WP-83: Backtest Lab & Equity Curves, Underwater Drawdown, Monthly Heatmap Matrix, Monte Carlo 1,000-Iteration Confidence Bands, and Parameter Sensitivity Matrix (v0.7.0)
- Completed WP-15: Overview & Health Polish, IST Session Timeline, Quick Square-off, Free-Tier Quota Grid, and Live SSE Telemetry Stream (/api/v1/stream) v0.6.0
- Completed WP-53: Corporate Earnings Calendar, T-1 Pre-Announcement Blackout Tracker (RC-09), EPS Surprise History, and LLM Analysis Modal
- Completed WP-45: AI-Scored News Feed, Signal Explorer, and Decision Journal with interactive LLM chain-of-thought modal
- Completed WP-32: Risk Console with 11 gates, sector 30% cap, and kill-switch failure drill merged to main
### Next 3 actions
1. Build WP-64: UI polish, accessibility, high-DPI contrast tuning, and keyboard shortcuts.
2. Build WP-61: Free-tier quota meters & burn-in monitoring.
3. Build WP-95: Live control screens & execution gateway reconciliation.
### Known issues / tech debt
- (none yet)
### Key files to read first
- web/src/styles/tokens.css
- web/src/components/layout/AppHeader.tsx
- web/src/components/layout/NavigationBar.tsx
- web/src/views/BacktestView.tsx
- web/src/views/OverviewView.tsx
- web/src/views/EarningsView.tsx
- web/src/views/NewsView.tsx
- web/src/views/JournalView.tsx
- web/src/App.tsx

## 4. CONTRACT AND INTEGRATION (shared, append-only, newest first)
Format: YYYY-MM-DD - [contract vX.Y] what changed - who - impact on the other side
- 2026-11-07 - [contract v0.7.0] added /backtest/runs and /backtest/runs/{id} endpoints, BacktestSummary, BacktestDetail, BacktestTrade, MonthlyReturn, and MonteCarloBand models - utkrist - ready for Shaan backend backtest engine implementation
- 2026-11-07 - [contract v0.6.0] added /stream SSE endpoint, StreamTickEvent, StreamQuoteEvent, and BotActivityLog models - utkrist - ready for Shaan backend SSE streaming implementation
- 2026-11-07 - [contract v0.5.0] added /earnings/calendar and /earnings/blackouts endpoints, EarningsEvent model with T-1 blackout and EPS surprise metrics - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.4.0] added /news and /journal/decisions endpoints, NewsItem, DecisionJournalEntry models with sentiment polarity and LLM reasoning - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.3.0] added /risk/metrics endpoint, RiskMetricsResponse, RiskGateCheck, and SectorExposure models - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.2.0] added /orders, /trades/history, square-off, order cancellation, and Order/ClosedPosition models - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.1.0] initial OpenAPI 3.1 draft for health, system, config, portfolio, positions - utkrist - ready for Shaan review and backend implementation
- 2026-11-03 - [contract none] project started - both - n/a

## 5. DECISIONS (ADR index)
| ID | Date | Decision | Why |
|----|------|----------|-----|
| D-001 | 2026-11-03 | Project name: Vantage | chosen by Shaan |
| D-002 | 2026-11-03 | Stateless tick worker on Render free + Cloudflare cron scheduler | no free always-on server without a card |
| D-003 | 2026-11-03 | No Redis; Postgres + in-memory cache | Upstash free cap (500k commands/month) too low for the minute loop |
| D-004 | 2026-11-03 | Reddit dropped as a source | new free API access reportedly closed (Oct 2026) |
| D-005 | 2026-11-03 | Paper first; real money on Upstox only after the written gates (plan 15.5) | safety; backtest and burn-in first |
| D-006 | 2026-11-03 | Universe = NIFTY 50 | matches the planned 2-year backtest |
| D-007 | 2026-11-03 | Contract-first (OpenAPI), config-as-data control plane, monorepo | lets Shaan and Utkrist work in parallel |
| D-008 | 2026-11-03 | Broker is Upstox (not Angel One). Data via read-only Analytics Token | Shaan's broker; token is free, 1-year, no daily login |
| D-009 | 2026-11-03 | Live trading on Upstox is an intended Phase 9 through an isolated execution gateway | stated goal; static IP and daily order token need a separate component |
| D-010 | 2026-11-07 | Design Direction A (Warm Amber Terminal) adopted | Dense trading terminal with single brass accent #d29922 and tabular numerals |

## 6. OPEN DECISIONS / QUESTIONS
| ID | Question | Recommendation | Owner | Due |
|----|----------|----------------|-------|-----|
| O-1 | Trading style: long-only intraday + swing (max 5 days); paper-only intraday shorts with forced square-off? | yes | shaan | week 1 |
| O-2 | Decision timeframe: evaluate on 5-minute bar closes, tick every minute | yes | shaan | week 1 |
| O-3 | Virtual capital for paper trading | INR 10,00,000 (editable) | shaan | week 1 |
| O-4 | Repo visibility (public = unmetered Actions; private = 2,000 min/month) | private | both | week 0 |
| O-5 | Frontend visual direction and type pairing | Direction A adopted (Warm Amber Terminal) | utkrist | done |
| O-6 | Historical intraday depth available free for the backtest | decided in WP-01 | shaan | week 0 |
| O-7 | Static IP source for live orders (free-tier VM with card, home static IP, paid proxy, small VPS) | decide after week-0 checks | shaan | before WP-90 |
| O-8 | Live starting capital, caps and stop conditions | write down before WP-96 | shaan | before WP-96 |

## 7. BLOCKERS
- (none)

## 8. ENVIRONMENT AND CONFIG FACTS (no secrets)
- Env var names used: (fill as created) e.g. DATABASE_URL, TICK_HMAC_SECRET, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, GEMINI_API_KEY, GROQ_API_KEY, UPSTOX_ANALYTICS_TOKEN, UPSTOX_TOKEN_EXPIRY
- Neon branches: main (prod), dev
- Market hours (IST): 09:15-15:30 Mon-Fri; tick window 08:55-16:00 IST; cron expressions are in UTC

## 9. REPO MAP (keep current)
Planned layout (update when real):
- /bot      Python 3.12 FastAPI service (Shaan)
- /web      React + TypeScript frontend (Utkrist)
- /contract openapi.yaml, mock config (both; changes need both approvals)
- /infra    render.yaml, Cloudflare Worker (wrangler.toml), CI helpers
- /gateway  live execution gateway (Phase 9, separate deployable)
- /docs     STATUS.md, ADRs, runbooks, spike report
- /scripts  one-off tools (backfill, exports)

## 10. SESSION LOG (last 10, newest first)
- 2026-11-03 - planning - master plan v1.0 written; STATUS.md created - claude (shaan)

## 11. CONVENTIONS (reminder for Claude)
- Small PRs; one WP per branch named wp-NN-short-name.
- Every risk limit has a test proving it can trigger. Execution accepts only a signed RiskApproval.
- Every tunable value is a config registry entry (schema, default, min, max, unit, description).
- Dates in IST for humans, UTC in storage and cron.
- No secrets in git, logs or this file.
- Live order code exists only in /gateway and /bot/live, behind LIVE_BUILD_ENABLED (default false) and a Telegram-confirmed arm step.
