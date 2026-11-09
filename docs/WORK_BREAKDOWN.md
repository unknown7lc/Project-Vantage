# Project Vantage — Master Work Breakdown & Ownership Matrix

> **Source of Truth**: Project Vantage Master Development Plan (Phases 0 through 8)  
> **Repository**: [GitHub `unknown7lc/Project-Vantage`](https://github.com/unknown7lc/Project-Vantage)  
> **Production Deployment**: [Cloudflare Pages `project-vantage.pages.dev`](https://project-vantage.pages.dev)  
> **Current Date**: November 2026 | **Current Phase**: Phase 1 (Alpha Core & Control Plane)

---

## 1. Executive Summary & Responsibility Division

| Partner | Role | Primary Domain Ownership | Current Status |
| :--- | :--- | :--- | :--- |
| **Utkrist (`UTK-TCW`)** | **Frontend & Control Plane Lead** | `/web` (React 19 + TypeScript + Vite, trading dashboards, charts, risk screens, strategy controls), co-owner of `/contract` and `STATUS.md`. | **Ahead of Schedule**: 6 major UI work packages delivered and merged to `main`. |
| **Shaan** | **Backend & Trading Systems Lead** | `/bot` (FastAPI, Neon PostgreSQL, Upstox data adapters, minute tick engine, risk evaluator, paper accounting, execution gateway), co-owner of `/contract` and `STATUS.md`. | **Ready to Begin**: Database schema v1, data adapter, and bot tick framework pending. |
| **Both (Joint)** | **Architectural & Safety Leads** | System contracts (`/contract/openapi.yaml`), accounts & secrets (WP-00), failure drills, and Go/No-Go milestone gates. | Monorepo active, contract v0.3.0 established. |

---

## 2. Overall Progress Gauge

```
Utkrist (/web):  [██████████████████░░] 9 / 10 Active Milestones Completed (90%)
Shaan (/bot):    [░░░░░░░░░░░░░░░░░░░░] 0 / 18 Active Milestones Completed (0%)
Contract/Shared: [████████░░░░░░░░░░░░] 3 / 8 Joint Milestones Completed (37.5%)
```

---

## 3. Work Completed To Date (Merged into `main`)

| WP ID | Package Title | Owner | Merged PR / Commit | Features Delivered |
| :--- | :--- | :--- | :--- | :--- |
| **WP-00** | Accounts & Secrets Bootstrap | Both | `main` | GitHub, Cloudflare Pages, Vercel, Telegram credentials and environment setup. |
| **WP-02** | Repository Skeleton & Production CI | Both | PR #1 | React 19 + TypeScript + Vite + ESLint scaffold deployed live on Cloudflare Pages (`project-vantage.pages.dev`). |
| **WP-03** | Contract v0 (OpenAPI 3.1) & Typed Mock Client | Both | `main` (v0.3.0) | `/contract/openapi.yaml`, `CHANGELOG.md`, typed API client with artificial latency & auto-fallback. |
| **WP-14** | Design System & App Shell | Utkrist | PR #3 | **Direction A (Warm Amber Terminal)** tokens, `AppHeader`, `NavigationBar`, `DenseTable`, `StatCard`, `PnlDisplay`, `Badge`. |
| **WP-26** | TradingView Charts & Technical Overlays | Utkrist | PR #4 | `lightweight-charts` v5.2 integration, 1m/5m/15m/1D intervals, volume histogram, trade markers, EMA stack, RSI, ADX, ATR. |
| **WP-33** | Schema-Driven Strategy Controls | Utkrist | PR #5 | Dynamic `SchemaField` sliders/toggles, human-friendly parameter titles with monospace registry chips, Telegram 2FA warnings, immutable audit log. |
| **WP-25** | Positions, Orders Book & Trading Desk | Utkrist | PR #6 | 4 sub-tabs (*Open Positions*, *Working Orders*, *Order History*, *Closed Trades*), instant Market & Limit paper order placement, individual square-off, 2-stage armed `FLATTEN ALL`, and browser `localStorage` persistence. |
| **WP-32** | Risk Console & Kill-Switch Circuit Breakers | Utkrist | PR #7 | Top risk budget gauges (leverage, daily drawdown, peak drawdown, beta, VaR), **Sector Concentration vs 30% Hard Cap**, 11 autonomous safety gates table, and interactive **Telegram `/kill` emergency drill modal**. |
| **WP-45** | AI-Scored News Feed, Signal Explorer & Decision Journal | Utkrist | PR #8 | Real-time news stream with LLM sentiment polarity gauge ($-1.0$ to $+1.0$), materiality classification, NIFTY 50 entity tags, and interactive **Decision Journal modal** explaining chain-of-thought rationale. |
| **WP-53** | Earnings Calendar & Blackout Tracker | Utkrist | `wp-53-earnings-calendar` | Dedicated Earnings screen: upcoming NSE earnings calendar, consensus vs actual EPS, Gate RC-09 pre-announcement blackout indicators ($T-1$), and post-earnings stock move tracker. |
| **WP-15** | Overview & Health Polish + Live SSE Stream | Utkrist | `wp-15-overview-health-sse` | Executive KPIs, IST Session Timeline, Quick Square-off, Free-Tier Quota Grid, and Live SSE Telemetry Stream (/api/v1/stream) with simulated tick pulse and OpenAPI v0.6.0. |
| **WP-83** | Backtest Lab & Equity Curves | Utkrist | `wp-83-backtest-lab` | 2-year NIFTY 50 backtest explorer, interactive SVG equity curve vs benchmark, underwater drawdown chart with RC-05 cap, monthly returns heatmap matrix, Monte Carlo 1,000-iteration confidence intervals, parameter sensitivity plateau, and simulated trade log. |
| **WP-64** | UI Polish, Accessibility & Terminal Shortcuts | Utkrist | `wp-64-ui-polish-mobile` | Mobile phone responsive layout across all viewports (375px-1200px), touch momentum scrolling, terminal hotkeys (`1-9` tab jumping, `Esc` modal dismissal, `?`/`h` cheat sheet overlay), and a11y focus rings. |
| **WP-95** | Live Execution Gateway Control Screen | Utkrist | `wp-95-live-gateway` | Phase 9 locked gates strip (10 institutional gates), daily Upstox 2FA order token flow, dedicated static IP heartbeat monitor (203.0.113.42), 3-way broker OMS reconciliation, and 3-step armed switch (OpenAPI v0.8.0). |

---

## 4. What Work is TO BE DONE — By Owner

### Part A: Utkrist's Roadmap (`/web` & `/bot` API / DB)

**100% OF PLANNED WEB WORK PACKAGES COMPLETED!** All 13 screens, control surfaces, modals, charts, and Phase 9 gates specified in the Master Development Plan are fully implemented, typed, and lint-clean on the frontend, merged to `main` via PR #18.

Following the backend redistribution agreement (2026-11-09), Utkrist co-owns the `/bot` backend for Database modeling, FastAPI Control Plane endpoints, and Telegram webhook dispatching:

| Priority | WP ID | Title | Target Milestone | Description & Scope to Build |
| :---: | :--- | :--- | :---: | :--- |
| **Completed** | **WP-10** | **Database Schema v1 & Migrations** | Phase 1 (Week 2) | Neon PostgreSQL tables: `ticks`, `candles_1m`, `candles_5m`, `orders`, `positions`, `trades`, `config_registry`, and `audit_log` with Alembic migrations (merged PR #19). |
| **Completed** | **WP-11** | **Control Plane API & Config Registry** | Phase 1 (Week 2) | FastAPI control plane endpoints (`/api/v1/config`, `/api/v1/health`, `/api/v1/system/status`), admin key auth, and config change audit logging matching OpenAPI v0.9.0 (merged PR #19). |
| **Completed** | **WP-13** | **Telegram Bot Skeleton & Webhook** | Phase 1 (Week 3) | Telegram bot dispatcher: webhook receiver, operator user-id allowlist, `/status`, `/kill`, `/resume` command handlers, and 2FA challenge drills (branch `wp-13-telegram-bot`). |
| **Completed** | **WP-95** | **Live Execution Gateway Control Screen** | Phase 8 (Weeks 24-25) | Phase 9 locked gates, daily Upstox OTP order-token authorization flow, static IP heartbeat monitor, and live broker order reconciliation view. |
| **Completed** | **WP-64** | **UI Polish, Accessibility & Terminal Shortcuts** | Phase 5 (Weeks 15-16) | High-DPI layout optimizations, keyboard shortcut controls (`Esc` to dismiss modals, `1-9` for tab switching), mobile phone responsiveness, and dense contrast enhancements. |
| **Completed** | **WP-83** | **Backtest Lab Screen & Equity Curves** | Phase 7 (Weeks 21-23) | Interactive backtest explorer: 2-year equity curve vs NIFTY benchmark, underwater drawdown chart, Monte Carlo distribution graphs, and parameter sensitivity heatmaps. |
| **Completed** | **WP-15** | **Overview & Health Polish + Live SSE Stream** | Phase 1 (Weeks 2-6) | Connect `/api/v1/stream` Server-Sent Events listener to tick market latency, live prices, and portfolio equity across the app in real time without refreshing. |
| **Completed** | **WP-45** | **AI-Scored News Feed, Signal Explorer & Decision Journal** | Phase 3 (Weeks 10-12) | Real-time news stream with LLM sentiment polarity ($-1.0$ to $+1.0$), materiality classification, entity ticker tags, and an interactive **Decision Journal modal** explaining *why* the bot entered or skipped a trade. |
| **Completed** | **WP-53** | **Earnings Calendar & Blackout Tracker** | Phase 4 (Weeks 13-14) | Dedicated Earnings screen: upcoming NSE earnings calendar, consensus vs actual EPS, pre-announcement blackout indicators ($T-1$), and post-earnings stock reaction tracker. |

---

### Part B: Shaan's Roadmap (`/bot` Core, Feeds & Execution)

| Priority | WP ID | Title | Target Milestone | Description & Scope to Build |
| :---: | :--- | :--- | :---: | :--- |
| **NEXT** | **WP-01** | **Free-Tier Verification Spike** | Phase 0 (Week 0) | Verify Render free web service sleep/wake behavior, Neon PostgreSQL auto-suspend timing (5 min), and Cloudflare cron minute trigger reliability. |
| **Phase 1** | **WP-12** | **Tick Framework, Distributed Locks & Calendar** | Phase 1 (Week 3) | The minute tick loop: NSE trading calendar gate (09:15-15:30 IST), holidays, and Postgres advisory locks to prevent overlapping cron runs. |
| **Phase 1** | **WP-20** | **Upstox Data Adapter** | Phase 1 (Week 4) | Ingest live market data using read-only Upstox Analytics Token (1-year validity), rate-limit handling, quote caching, and token expiry alert. |
| **Phase 1** | **WP-21** | **Bars, Indicators & NIFTY 50 Universe** | Phase 1 (Week 4) | In-memory 1m and 5m OHLCV bar aggregator, EMA-20, EMA-50, RSI-14, ATR-14, and ADX calculation engine for the 50 constituent stocks. |
| **Phase 1** | **WP-22** | **Paper Broker & Accounting Engine** | Phase 1 (Week 5) | Virtual broker simulator: virtual margin tracking, limit order queue matching, STT/brokerage/exchange tax calculations, and 5 bps slippage model. |
| **Phase 1** | **WP-23** | **Strategy Engine v1 & Decision Journaling** | Phase 1 (Week 5) | Implementation of `trend_breakout` and `mean_reversion` strategy rules, signal evaluation, and structured JSON decision logging. |
| **Phase 1** | **WP-24** | **Historical Backfill & Data Archive** | Phase 1 (Week 6) | Pipeline to download and archive 2 years of NIFTY 50 1-minute historical bars for backtesting into Parquet/Postgres. |
| **Phase 2** | **WP-30** | **Risk Engine v1 & Pre-Trade Approval** | Phase 2 (Weeks 7-8) | Implementation of the 11 autonomous risk gates: `RiskApproval` object required for every order, hard caps on position size and daily loss. |
| **Phase 2** | **WP-31** | **Trade Alerts & Daily Telegram Digests** | Phase 2 (Week 9) | Automated Telegram messages: immediate fill alerts, daily PnL summaries at 15:30 IST, and risk breach notifications. |
| **Phase 3** | **WP-40** | **LLM Gateway (Gemini Flash + Groq Fallback)** | Phase 3 (Week 10) | LLM client wrapper with strict daily quota counter (max 60 calls/day), caching, and secondary fallback. |
| **Phase 3** | **WP-41** | **Financial News Ingestion Pipeline** | Phase 3 (Week 10) | RSS/News scrapers for NSE corporate announcements, deduplication, and entity ticker extraction. |
| **Phase 3** | **WP-42** | **AI News Sentiment Scoring** | Phase 3 (Week 11) | Structured prompt pipeline to evaluate news materiality and output polarity score ($-1.0$ to $+1.0$). |
| **Phase 3** | **WP-43** | **Signal Fusion v2 & News-Shock Breaker** | Phase 3 (Week 12) | Blending technical momentum scores with news sentiment; freezing long entries if negative news shock occurs. |
| **Phase 4** | **WP-50-52**| **Earnings Ingestion & Blackout Gate** | Phase 4 (Weeks 13-14) | Automatic detection of quarterly result dates and enforcement of the $T-1$ entry blackout window. |
| **Phase 7** | **WP-80-82**| **2-Year Backtesting Engine & Walk-Forward** | Phase 7 (Weeks 21-23) | Running historical simulations across 24 months of tick data to verify Sharpe ratio $>1.5$ and max drawdown $<12\%$. |
| **Phase 8** | **WP-90-94**| **Live Execution Gateway & UpstoxBroker** | Phase 8 (Weeks 24-25) | Static IP gateway, daily live order token generation flow, sandbox shadow mode, and live order execution safety gates. |

---

### Part C: Shared & Joint Responsibilities

| WP ID | Package Title | Purpose & Exit Criteria |
| :--- | :--- | :--- |
| **WP-60** | **Control Coverage Audit** | Mutual walkthrough verifying that every parameter in `config_registry` is fully editable via Web UI and guarded by Telegram 2FA. |
| **WP-61** | **Free-Tier Quota Guard** | Verify that Render hours ($<750\text{h}$), Neon compute ($<100\text{ CU-h}$), and LLM calls ($<60/\text{day}$) stay within free tiers with alarms at $70\%$ and $90\%$. |
| **WP-62** | **Failure Drills & Disaster Runbook** | Joint quarterly drill testing recovery from dropped ticks, stale data, database disconnects, and Telegram `/kill`. |
| **WP-63** | **Security & Secrets Review** | Pre-production audit ensuring zero API tokens, passwords, or Upstox secrets are committed to git or exposed in browser bundles. |
| **WP-70** | **4-Week Paper Burn-In Monitoring** | 20 consecutive trading days of automated paper trading with zero unhandled crashes and strict daily review logs. |
| **WP-84** | **Backtest Go/No-Go Review** | Formal sign-off on 2-year backtest metrics (Sharpe ratio, profit factor, max drawdown) before any real capital is funded. |
| **WP-96** | **Go-Live Readiness Review** | Verification of all 10 Phase 9 safety gates before toggling `PAPER` to `LIVE`. |
| **WP-97** | **Staged Live Pilot** | Trading 1 single micro lot on real money with tight risk caps ($0.25\%$ equity) for the first 2 weeks. |

---

## 5. Next Immediate Action Plan

1. **For Utkrist (`/web`)**:
   - Begin **WP-45**: AI-Scored News Feed, Signal Explorer & Decision Journal screens on branch `wp-45-news-signals-journal`.
2. **For Shaan (`/bot`)**:
   - Complete **WP-01** (Free-tier verification spike) and scaffold **WP-10** (Database schema & migrations).
3. **Synchronization**:
   - As `/bot` API endpoints come online, `/web` switches seamlessly from mock fixtures to live backend data through `/contract/openapi.yaml`.

