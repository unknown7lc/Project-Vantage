# PROJECT VANTAGE - PROJECT STATUS

> Paste this whole file at the start of every new Claude chat. Keep it under ~250 lines.
> Last updated by: Shaan (Claude) on 2026-11-12

## How Claude should use this file
1. Treat this file as the current truth about the project. Plan details live in the Master Plan PDF (WP IDs match).
2. Do not assume file contents. Ask for exact paths and line ranges; I will run the read via the filesystem MCP.
3. Edit only your owner's section (Bot = Shaan, Web = Utkrist). Shared sections: append, never rewrite.
4. At the end of a session, output a ready-to-paste patch for this file (changed sections only).
5. Never write secrets, tokens or keys here. Names of env vars only.
6. Work step by step: give one step, wait for my confirmation, then give the next.

## 0. Snapshot (shared - update every session)
- Phase: 0 - Verify and bootstrap (web done on mocks; bot scaffold, Telegram bot, profiles schema, trade alerts and LLM gateway merged; paper broker core built) | Next milestone: M1 "Alpha" (target week 6)
- Overall health: AMBER - WP-01 spike: Render free rejected (check 1 NO-GO); Railway free CONFIRMED as host (D-019 final: 408 of 408 per-minute pings first try on 11 Nov, cold wake 1.3-1.5 s, $0.0038 per market day, O-9 resolved); checks 11 and 12 done; bot deploy pending WP-12 & WP-20
- Bot mode: PAPER (live is locked until the Phase 9 gates pass; live code lives only in /gateway)
- URLs: bot API: (none yet) | web: https://project-vantage.pages.dev | worker: spike only (vantage-spike-cron, per-minute cron live) | host test: https://project-vantage-hello.up.railway.app (throwaway)
- Last market-day tick OK: n/a | Missed ticks, last 5 trading days: n/a
- Free-tier meters (estimates): Railway ~$0.0081 total spike usage to 12 Nov (hello service ~$0.0038 per market day; real bot target ~250MB RAM / 0.05 vCPU projects to ~$0.76/mo against the $1 credit) | Neon CU-h 0/100 | Neon storage 0/0.5 GB | LLM calls/day 0
- Naming: everything is called "Project Vantage". Where spaces are not allowed (repo, service slugs, URLs) use "Project-Vantage".

## 1. Work packages (owner edits only own rows)
State: todo | doing | review | done | blocked

| WP | Title | Owner | State | Notes / PR |
|----|-------|-------|-------|------------|
| WP-00 | Accounts and secrets (GitHub, Render, Neon, Cloudflare, Vercel, Telegram, LLM keys, Upstox developer app + Analytics Token) | both | review | Shaan's side done 2026-11-04; Utkrist's GitHub and Cloudflare Pages are in use; confirm with Utkrist, then close |
| WP-01 | Free-tier verification spike (Section 14 of plan) | shaan | doing | branch wp-01-railway-results; done: checks 1 (Render NO-GO), 11, 12, Railway overnight extension and per-minute market-day run (D-019 final 2026-11-12); running: check 9; remaining: checks 3, 4, 5, 8, 16 (need a bot Dockerfile); see docs/spike-report.md |
| WP-02 | Repo skeleton, CI, hello-world deploys | both | done | web live on Cloudflare Pages: https://project-vantage.pages.dev; bot deploy pending WP-12 and WP-20 (host is Railway, D-019 final) |
| WP-03 | Contract v0 (OpenAPI) + mock server | both | done | /contract/openapi.yaml v0.8.0, typed mock fixtures and UI client fully integrated |
| WP-10 | DB schema v1 + migrations | utkrist | done | Neon PostgreSQL tables (ticks, candles_1m, orders, positions, trades, config_registry, audit_log) + Alembic 0001 migration merged via PR #19 |
| WP-11 | Control plane, config registry, audit, auth | utkrist | done | FastAPI endpoints (/api/v1/health, /config, /status, /audit), Pydantic schemas from openapi.yaml v0.9.0, admin key auth merged via PR #19 |
| WP-12 | Tick framework, locks, calendar | shaan | todo | tick every minute, decisions on 5-minute closes (D-021); coordinate with Utkrist on TickRun and SystemState.halted; keep RAM lean (target about 250 MB, D-019); calls PaperAccount (WP-22); market_clock.py still needs the NSE holiday calendar and its closing phase starts 15:15 while intraday.squareoff_time defaults 15:10 |
| WP-13 | Telegram skeleton (send, webhook, allowlist) | utkrist | done | Webhook receiver, fail-closed allowlist, secret check, /kill, /resume, 2FA drills, setup CLI merged via PR #23 |
| WP-14 | Design system + app shell | utkrist | done | Direction A tokens, AppHeader, NavigationBar, DenseTable, StatCard, PnlDisplay, Views merged |
| WP-15 | Overview + Health screens (mock data) | utkrist | done | Executive KPIs, IST Session Timeline, Quick Square-off, Free-Tier Quota Grid, and Live SSE Telemetry Stream (/api/v1/stream) v0.6.0 |
| WP-20 | Data adapter (Upstox Analytics Token), rate limits, expiry warning | shaan | todo | |
| WP-21 | Bars, indicators, NIFTY50 universe | shaan | todo | stays with Shaan (agreed 2026-11-12); the Bar dataclass in bot/app/paper/fills.py is the shape the paper broker consumes (tz-aware open time, OHLC as Decimal, integer volume) |
| WP-22 | Paper broker, fees, slippage, accounting | both | done | Core merged (PR #27); WP-22b PostgresAccountStore + Alembic 0004 (paper_account_state, tick_runs.rss_mb/cold_start) + legacy squareoff key removal merged |
| WP-23 | Strategy engine v1 + decision journal | shaan | todo | proposal (not yet reviewed): each signal carries a horizon tag INTRADAY or SWING from fixed rules, no LLM |
| WP-24 | Historical backfill + backtest data archive | shaan | todo | start early; chunks of 30 days or less, keys NSE_EQ\|ISIN (check 12) |
| WP-25 | Positions, Orders, PnL screens | utkrist | done | 4 sub-tabs (Positions, Working Orders, History, Closed Trades), square-off, flatten all, paper order modal & persistence merged |
| WP-26 | Charts + instrument detail | utkrist | done | TradingView lightweight-charts, 1m/5m/15m/1D, volume histogram, trade markers, indicator suite merged |
| WP-30 | Risk engine v1 + RiskApproval + tests | shaan | todo | proposal (not yet reviewed): approval also checks swing eligibility (swing.enabled, no earnings inside the planned hold, overnight exposure cap, cash for delivery); the RiskApproval carries the horizon |
| WP-31 | Trade alerts, digests, commands | utkrist | done | Interactive commands (/positions, /orders, /pnl, /risk, /digest), Appendix B trade entry alert, exit alert with all exit reasons, multi-profile daily digest, API endpoints, 45 tests merged via PR #25 |
| WP-32 | Risk console screen | utkrist | done | Risk budget gauges, sector 30% concentration, 11 gates table, kill-switch drill merged |
| WP-33 | Strategy controls (schema-driven) | utkrist | done | SchemaField controls, human-friendly labels, key badges, category filtering, audit trail view, sensitive 2FA warnings merged |
| WP-40 | LLM gateway | utkrist | done | Provider chain (Gemini Flash Lite, Groq, OpenRouter), <60 calls/day quota tracker, circuit breaker, JSON repair, SHA256 cache, Alembic 0003, 57 tests merged via PR #26 |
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
| WP-64 | UI polish, accessibility, performance | utkrist | done | Mobile phone responsiveness, touch targets, terminal keyboard shortcuts (1-9, Esc, ?/h cheat sheet modal), focus rings & high-contrast tuning |
| WP-70 | Burn-in monitoring + weekly review | both | todo | |
| WP-80 | Backtest harness (same code path) | shaan | todo | |
| WP-81 | Backtest data prep (2y NIFTY50, costs, adjustments) | shaan | todo | TMPV history before 2025-10-14 is not demerger-adjusted; get historical NIFTY 50 membership (survivorship); the fee schedule needs dated rates for the 2-year window (NSE transaction charge was 0.00297% before 1 Mar 2026) |
| WP-82 | Backtest runs + walk-forward + sensitivity | shaan | todo | |
| WP-83 | Backtest Lab screen + report | utkrist | done | Backtest Lab, Equity Curve vs NIFTY Benchmark, Underwater Drawdown, Monthly Heatmap, Monte Carlo 1000-run bands, Parameter Sensitivity & Trade Log (OpenAPI v0.7.0) |
| WP-84 | Go/no-go review document | both | todo | |
| WP-90 | Static IP solution (decide O-7, register with Upstox) | shaan | todo | |
| WP-91 | Daily Upstox order-token flow (request + phone approval + webhook) | shaan | todo | |
| WP-92 | Execution gateway + UpstoxBroker | shaan | todo | |
| WP-93 | Live safety layer (caps, kill switch, reconciliation) | shaan | todo | |
| WP-94 | Sandbox + shadow-mode testing | shaan | todo | reconcile the fee model against the first real Upstox contract note |
| WP-95 | Live control screens | utkrist | done | Live Execution Gateway Control Screen, Phase 9 locked gates strip (10 gates), daily Upstox 2FA order token flow, static IP heartbeat (203.0.113.42), 3-way broker OMS reconciliation, and 3-step armed switch (OpenAPI v0.8.0) merged via PR #18 |
| WP-96 | Go-live review (gates in plan 15.5) | both | todo | |
| WP-97 | Staged live pilot | both | todo | |

## 2. BOT - owner: Shaan (updated by Shaan's Claude)
### Current focus
- WP-01 spike: O-9 is confirmed (D-019 final). Remaining: set crons = [] after the 12 Nov market-day run ends (10:30 UTC), checks 3, 4, 5, 8, 16 from the Railway service (needs a bot Dockerfile), desk checks 10, 13-15, 17-19, check 9 after 16 Nov. WP-22 core is built; next build is WP-12 (tick framework, holiday calendar, calls PaperAccount) and WP-20 (Upstox data adapter) with Utkrist. O-1 to O-3 are settled (D-020 to D-022); schema 0002 is merged (contract v0.10.0); Utkrist builds the WP-22 persistence adapter.
### Done recently (last 5)
- 2026-11-12 WP-22 core built and tested (bot/app/paper): Upstox charges re-verified (intraday round trip INR 82.88 on INR 1,00,000, 0.083%; INR 56.14 on INR 25,000, 0.22%), slippage, fills (market, limit, stop, bracket), accounting (partial closes, net P&L, R-multiple), per-profile PaperAccount (cash, queued orders, equity, snapshot and restore); all paper tests green; rules recorded in D-023; adapter handoff notes in section 4. WP-31 and WP-40 went to Utkrist (already merged); Shaan keeps WP-12, WP-20, WP-21.
- 2026-11-12 O-9 confirmed (D-019 final): per-minute market-day run read: 408 of 408 pings from 03:43 to 10:30 UTC on 11 Nov, all 200 on the first attempt, no 429, warm latency mostly 200-550 ms (slowest 1,120 ms), the service never slept; Usage $0.0043 to $0.0081 (memory 31.75 GB-min $0.0073, CPU 1.59 vCPU-min $0.0007, egress 0), so about $0.0038 for the day, about 37 MB average and about 0.1% of a vCPU, in line with the model; the 12 Nov morning wake (03:25 UTC) woke on the first attempt in 1,330 ms. For the real bot: 250 MB RSS and 0.05 vCPU average is about $0.76 a month; every 50 MB of RSS adds about $0.11.
- 2026-11-11 O-1, O-2, O-3 settled (D-020, D-021, D-022): intraday primary with a configurable square-off, swing off until intraday has run clean, max hold 10 days; decisions on 5-minute closes by default, decision timeframe configurable; paper capital INR 1,00,000 for the default profile plus a second paper profile at the real live amount (O-8 open). Schema 0002 and the contract change were requested from Utkrist and merged 2026-11-12 (PR #24).
- 2026-11-11 O-9 overnight extension passed: 25 of 25 pings woke on the first attempt (10 Nov 19:20 to 11 Nov 03:20 UTC, 1.07-2.34 s, median about 1.5 s, every ping a cold start); whole Railway era 60 of 61 (the one failure is the 429 at 14:40 UTC on 10 Nov, which never repeated). Usage $0.0043 for about 20 h (memory 16.39 GB-min $0.0038, CPU $0.0005, egress 0). For the real bot: about 9,400 awake minutes a month means about $2.16 per GB of RSS plus $4.34 per average vCPU, so target about 250 MB RSS and low CPU to stay inside $1.
- 2026-11-10 O-9 Railway hello test 1 passed the pre-set rule: 36 pings (07:20-19:00 UTC, every 20 min, Serverless on, Singapore), 35 woke on the first attempt in 1.1-2.0 s (median about 1.4 s, every ping a cold start); 1 failure at 14:40 UTC (429 on all 6 attempts, no log lines in that window so the container never started, next ping fine). Cost for about 12 h: $0.0025.
### Next 3 actions
1. WP-22b with Utkrist: he builds the persistence adapter from the section 4 handoff notes; agree the trades.realized_pnl_paise net proposal and the paper_account_state table (Alembic 0004); then WP-12 (tick framework, holiday calendar, TickRun and SystemState.halted) and WP-20 with Utkrist.
2. WP-01 wrap-up: after 10:30 UTC on 12 Nov optionally export the PINGS KV namespace once more (second full day), then deploy the Worker with crons = []; delete the Render service vantage-spike-hello; checks 3, 4, 5, 8, 16 from Railway once a bot Dockerfile exists; desk checks 10, 13-15, 17-19; check 9 after 16 Nov.
3. Neon dev check (alembic upgrade head and app.seed against the live Neon dev branch: PostgreSQL compatibility, SSL mode, timezones) and Telegram set-webhook after the Railway deploy: agree with Utkrist who runs them (DATABASE_URL lives in Shaan's private note); decide O-8 (live capital and the second paper profile amount; the seeded live_pilot INR 25,000 is a placeholder) before WP-96.
### Known issues / tech debt
- All secrets currently live in a private note, not in platform settings (fix in WP-02).
- Spike leftovers to delete or rotate: Render service vantage-spike-hello (rejected, delete it), Railway service project-vantage-hello (keep until the bot is deployed there), Cloudflare Worker vantage-spike-cron (per-minute cron Mon-Fri 03:25-10:30 UTC; set crons = [] after the 12 Nov run), KV namespace PINGS (7-day TTL), secret REPORT_TOKEN, GitHub Actions workflow spike-schedule.yml (delete after the 16 Nov read), scripts/spike_history_depth.py and scripts/spike_nifty50_check.py (keep or move into WP-24).
- The Worker /report fire_rate_pct assumes one ping per minute: use it only with date=YYYY-MM-DD for a single per-minute market day; it is meaningless across days or at a 20-minute cadence.
- WORK_BREAKDOWN.md is stale (still lists Shaan scaffolding WP-10 and Utkrist starting WP-45); STATUS.md wins.
- Cloudflare Workers AI free daily limit not shown in the dashboard; measure in WP-01.
- Paper fee model: Upstox's own contract-note rounding is unverified (paise per charge, GST once on the taxable sum); reconcile against the first real contract note (WP-94). Dated fee schedules for the 2-year backtest are WP-81.
- Paper fills assume whole-order fills (no volume participation cap); the 15:15-15:28 candles carry zero volume, so a participation cap must not be added without handling that.
### Key files to read first
- bot/app/paper (common.py, fees.py, slippage.py, fills.py, accounting.py, account.py) and bot/tests/test_paper_*.py, docs/spike-report.md, infra/spike/worker (wrangler.toml, src/index.js), bot/app/market_clock.py (WP-12 replaces the holiday TODO)

## 3. WEB & BOT API - owner: Utkrist (updated by Utkrist's Claude)
### Current focus
- Completed WP-10, WP-11, WP-13, WP-22b (PostgresAccountStore + Alembic 0004), WP-31, WP-40 and Schemas 0001-0004 / Contract v0.10.0. Ready for Shaan's WP-12 tick engine integration (`app/engine/ports.py`).
### Done recently (last 5)
- 2026-11-13 Completed WP-22b: PostgresAccountStore (`load`/`save` in one transaction), Alembic 0004 (`paper_account_state`, `tick_runs.rss_mb`/`cold_start`), removed legacy `execution.intraday_squareoff_time`, 146 passing tests
- 2026-11-12 Merged PR #26: WP-40 LLM gateway, Gemini Flash Lite primary, Groq fallback, daily quota tracker (<60 calls/day), circuit breaker, JSON repair, cache table (Alembic 0003), and 57 passing tests
- 2026-11-12 Merged PR #25: WP-31 Telegram trade entry/exit alerts, multi-profile daily digests, operator query commands (/positions, /orders, /pnl, /risk, /digest), API endpoints, and 45 passing tests
- 2026-11-12 Merged PR #24: Multi-profile paper accounts (O-3 default ₹1L, live_pilot ₹25K), horizon column (INTRADAY/SWING), exit reasons (TIME_STOP, MAX_HOLD), Alembic 0002, 5 new config keys, OpenAPI v0.10.0, and web client sync
- 2026-11-12 Merged PR #23: WP-13 Telegram bot webhook dispatcher, fail-closed allowlist, enforced webhook secret, setup CLI tool, silenced httpx token logs, and 38 passing tests
### Next 3 actions
1. Verify `PostgresAccountStore` against Shaan's `app/engine/ports.py` once pushed.
2. Stand by for news scoring (WP-42) and earnings extraction (WP-51) integration into the LLM gateway.
3. Verify live Neon PostgreSQL connection string and Railway container deployment.
### Known issues / tech debt
- (none - all 146 bot tests passing, ruff lint clean, frontend build and lint clean)
### Key files to read first
- bot/app/models.py (Profile, Position, Order, Trade, PaperAccountState, TickRun, LLMCall, LLMCache)
- bot/alembic/versions/0004_add_paper_account_state_and_tick_metrics.py
- bot/app/paper_store.py
- bot/app/llm/gateway.py
- contract/openapi.yaml (v0.10.0)

## 4. CONTRACT AND INTEGRATION (shared, append-only, newest first)
Format: YYYY-MM-DD - [contract vX.Y] what changed - who - impact on the other side
- 2026-11-13 - [contract none] WP-22b reply & delivery: (1) Confirmed `trades.realized_pnl_paise` = net of fees and `paper_account_state` as engine source of truth; (2) Alembic 0004 (`paper_account_state`, `tick_runs.rss_mb`/`cold_start`, deletes legacy `execution.intraday_squareoff_time` row); (3) `PostgresAccountStore` (`bot/app/paper_store.py`) implements `load(profile_id)` & atomic `save(profile_id, state, result)` detaching `orders.position_id` on full position close; (4) Removed `execution.intraday_squareoff_time` from `config_seed.py` & `web/src/mocks/fixtures.ts` (UI Session Timeline stays on `market_clock`); (5) `/kill` currently sets `SystemState.halted = True` only (does not flatten), matching Shaan's WP-12 design - utkrist - ready for `app/engine/ports.py` integration
- 2026-11-12 - [contract none] WP-22 core delivered (bot/app/paper, pure Python, no DB or FastAPI imports). Handoff notes for the persistence adapter (WP-22b) - shaan - utkrist: build WP-22b from these notes and reply here if any mapping is wrong
  1. API: PaperAccount(profile_id, starting_capital_paise, fill_model=None, fee_schedule=None). submit_entry(EntryOrder) and request_exit(position_id, ExitReason, quantity=None) queue orders; on_bar(symbol, Bar) returns a list of OrderEvent (fills and rejections; exits carry a ClosedTrade); cancel_pending_entries(symbol=None); equity_paise(marks), unrealized_paise(marks), cash_paise, realized_net_pnl_paise, total_fees_paise. Squareoff, time stop and max hold are engine jobs (WP-12): at the configured time the engine calls request_exit with the reason; the core never reads config.
  2. State: snapshot() returns JSON-safe data and PaperAccount.from_snapshot(data, fill_model=, fee_schedule=) rebuilds it (fee and slippage settings are not stored). Railway sleeps between ticks, so the loop is restore, run the tick's bars, snapshot, save once. The positions table has no initial_stop_loss and no unattributed entry fees (needed for R-multiples and fee splits on partial closes). Proposal: Alembic 0004 table paper_account_state (profile_id PK, snapshot JSONB, updated_at) as the engine's source of truth, with orders, positions and trades written as the ledger for the API, alerts and digests.
  3. Orders: core ids are ints per account, so prefix the profile id for the String(40) keys. OrderEvent maps to an orders row (status FILLED or REJECTED, filled_price, slippage_bps, fees_paise = fees.total, reject_reason, position_id). A queued order has no event until it fills, so the adapter writes the PENDING row when it calls submit_entry. Stop and target exits come back as synthetic STOP_LOSS and LIMIT events. orders.price is NOT NULL and WP-31 handle_orders floats it: store the limit price for LIMIT, the trigger for STOP_LOSS and the fill price for MARKET.
  4. Trades: ClosedTrade maps to one trades row per close, including partial closes (the position row keeps a reduced quantity while it is above zero). PROPOSAL (utkrist to confirm): trades.realized_pnl_paise = net_pnl_paise (after all fees; gross = realized + fees_paise), fees_paise = entry share plus exit fees, r_multiple is net based, side is the position side (BUY is long). The WP-31 win rate then counts net wins.
  5. Datetimes: Bar.ts must be timezone-aware; SQLite returns naive datetimes, so attach UTC when a row is naive.
  6. WP-31 alerts: for exit alerts the caller computes realized_pnl_pct (net pnl over entry value) and the holding time from ClosedTrade opened_at and closed_at; entry alert risk_paise, risk_pct and size_pct come from the RiskApproval (WP-30), not the account.
- 2026-11-12 - [workload redistribution agreed] Utkrist owns WP-31 and WP-40 (both already merged, PR #25 and #26); Shaan keeps WP-12, WP-20 and WP-21; WP-22 persistence adapter (WP-22b) is on Utkrist's side - both - Utkrist: please do not edit STATUS.md sections you do not own without pulling main first
- 2026-11-12 - [contract none] bot host (O-9) final (D-019): Railway free is the bot host; the per-minute run kept the service awake all day at about $0.0038, so memory-minutes dominate cost; target about 250 MB RSS and 0.05 vCPU for the real bot - shaan - bot/web: keep not polling the bot from the dashboard when the market is closed; log RSS from the first deploy (WP-12)
- 2026-11-12 - [contract none] WP-40 merged (PR #26): LLM gateway with priority fallback chain (Gemini Flash Lite, Groq, OpenRouter), daily quota tracker (<60 calls/day), per-provider circuit breaker, SHA256 cache, Alembic 0003, and live /system/status llm_calls_today meter - utkrist - ready for news scoring (WP-42) and earnings extraction (WP-51)
- 2026-11-12 - [contract none] WP-31 merged (PR #25): trade entry/exit alerts, multi-profile daily digest, operator commands (/positions, /orders, /pnl, /risk, /digest), and endpoints POST /telegram/alert/trade, /exit, /digest - utkrist - ready for tick engine integration (WP-12) and decision journal alerts (WP-32/WP-40)
- 2026-11-12 - [workload redistribution proposed] Utkrist proposed taking over WP-31 (trade alerts, daily digests, query commands building on WP-13) and WP-40 (LLM gateway with quota management) to balance load with Shaan - utkrist - enables parallel progress while Shaan implements WP-12 tick loop and WP-20 Upstox adapter
- 2026-11-12 - [contract v0.10.0] multi-profile and horizon architecture merged (PR #24): Alembic 0002, profiles table, profile_id and horizon (INTRADAY/SWING) on orders, positions, trades; TIME_STOP/MAX_HOLD exit reasons; GET /profiles and profile_id query filters; 5 new config keys - utkrist - bot/web: ready for WP-12 tick loop and WP-22 paper accounting
- 2026-11-12 - [WP-22 split agreed] Shaan builds schema-free core (dataclasses, fill model, fee calc, slippage, account obj); Utkrist builds persistence adapter (mapping account to orders, positions, trades with profile_id/horizon) - both - enables clean boundary and independent testing
- 2026-11-11 - [contract pending] multi-profile paper accounts and horizon (D-022): paper profiles table (id, name, starting capital in paise); profile_id and horizon (INTRADAY or SWING) on orders, positions and trades; exit reasons TIME_STOP and MAX_HOLD added to trades.exit_reason (Alembic 0002); profile selector on the portfolio, positions, orders and trades endpoints plus a profile list endpoint; per-profile Telegram digests later (WP-31) - shaan - utkrist: owns the schema and contract; requested by message 2026-11-11, not yet agreed
- 2026-11-11 - [contract none] new config registry keys requested: swing.enabled (false), swing.max_hold_days (10, max 10), intraday.squareoff_time (default 15:10 IST, editable), intraday.carry_to_swing_enabled (false), strategy.decision_timeframe (1m or 5m, default 5m); starting capital lives on the paper profile (default INR 1,00,000), not as a single key - shaan - utkrist: add to config_registry and the mock config
- 2026-11-11 - [contract none] bot host (O-9): Railway free passed the hello test (35 of 36 wakes, median 1.4 s) and the overnight extension (25 of 25), and is the provisional host; it sleeps after about 6 to 10 minutes idle and wakes on the next request, and dashboard or Telegram traffic wakes it too (cost). The $1 monthly credit means the bot should stay around 250 MB RAM or less. A stateless redesign is needed only if Railway fails and Vercel is chosen - shaan - bot/web: do not assume a long-lived process between ticks; avoid polling the bot from the dashboard when the market is closed
- 2026-11-10 - [contract none] bot host (O-9): Render free rejected (check 1 NO-GO); Railway free hello test running; if a serverless host (Vercel) were chosen the bot must be stateless per tick (bars from Neon each tick, no long-lived SSE) - shaan - bot/web: do not assume a long-lived process for WP-12, WP-21 or the stream endpoint until O-9 closes
- 2026-11-09 - [contract v0.9.0] added POST /telegram/webhook and POST /telegram/alert endpoints for WP-13 operator control and emergency kill-switch drills - utkrist - ready for live bot deployment
- 2026-11-09 - [contract v0.9.0] added PUT /config/{key}, GET /audit, ConfigUpdateRequest, ConfigUpdateResponse, AuditLogEntry, adminBearer security scheme, ConfigEntry.step/options - utkrist - implemented in /bot control plane (merged via PR #19)
- 2026-11-09 - [backend reallocation] Shaan and Utkrist agreed to divide /bot work: Utkrist takes WP-10 (DB schema & Alembic), WP-11 (FastAPI control plane & config registry), and WP-13 (Telegram webhook dispatcher); Shaan takes WP-01 (hosting & spike), WP-12 (tick loop & distributed locks), and WP-20 (Upstox data adapter) - both - enables parallel development across API and broker pipelines
- 2026-11-08 - [contract v0.8.0] added /live/status, /live/gates, /live/token/request, /live/token/verify, /live/arm, /live/disarm, /live/reconciliation, /live/reconcile endpoints, LiveGatewayStatus, Phase9Gate, DailyTokenStatus, BrokerReconciliationRecord, LiveArmRequest, LiveArmResponse models - utkrist - ready for Shaan backend live execution gateway implementation
- 2026-11-08 - [contract none] frontend hosting is Cloudflare Pages (https://project-vantage.pages.dev); bot host under review (O-9) - shaan - web: ALLOWED_ORIGINS on the bot will be the pages.dev address; VITE_API_BASE lives in Pages settings
- 2026-11-07 - [contract v0.7.0] added /backtest/runs and /backtest/runs/{id} endpoints, BacktestSummary, BacktestDetail, BacktestTrade, MonthlyReturn, and MonteCarloBand models - utkrist - ready for Shaan backend backtest engine implementation
- 2026-11-07 - [contract v0.6.0] added /stream SSE endpoint, StreamTickEvent, StreamQuoteEvent, and BotActivityLog models - utkrist - ready for Shaan backend SSE streaming implementation
- 2026-11-07 - [contract v0.5.0] added /earnings/calendar and /earnings/blackouts endpoints, EarningsEvent model with T-1 blackout and EPS surprise metrics - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.4.0] added /news and /journal/decisions endpoints, NewsItem, DecisionJournalEntry models with sentiment polarity and LLM reasoning - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.3.0] added /risk/metrics endpoint, RiskMetricsResponse, RiskGateCheck, and SectorExposure models - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.2.0] added /orders, /trades/history, square-off, order cancellation, and Order/ClosedPosition models - utkrist - ready for Shaan backend implementation
- 2026-11-07 - [contract v0.1.0] initial OpenAPI 3.1 draft for health, system, config, portfolio, positions - utkrist - ready for Shaan review and backend implementation
- 2026-11-04 - [contract none] Utkrist added as GitHub collaborator on Project-Vantage - shaan - n/a
- 2026-11-03 - [contract none] project started - both - n/a

## 5. DECISIONS (ADR index)
| ID | Date | Decision | Why |
|----|------|----------|-----|
| D-001 | 2026-11-03 | Project name: Vantage | chosen by Shaan |
| D-002 | 2026-11-03 | Stateless tick worker on Render free + Cloudflare cron scheduler | no free always-on server without a card; host part superseded by D-017 and D-019, scheduler stays |
| D-003 | 2026-11-03 | No Redis; Postgres + in-memory cache | Upstash free cap (500k commands/month) too low for the minute loop |
| D-004 | 2026-11-03 | Reddit dropped as a source | new free API access reportedly closed (Oct 2026) |
| D-005 | 2026-11-03 | Paper first; real money on Upstox only after the written gates (plan 15.5) | safety; backtest and burn-in first |
| D-006 | 2026-11-03 | Universe = NIFTY 50 | matches the planned 2-year backtest |
| D-007 | 2026-11-03 | Contract-first (OpenAPI), config-as-data control plane, monorepo | lets Shaan and Utkrist work in parallel |
| D-008 | 2026-11-03 | Broker is Upstox (not Angel One). Data via read-only Analytics Token | Shaan's broker; token is free, 1-year, no daily login |
| D-009 | 2026-11-03 | Live trading on Upstox is an intended Phase 9 through an isolated execution gateway | stated goal; static IP and daily order token need a separate component |
| D-010 | 2026-11-07 | Design Direction A (Warm Amber Terminal) adopted | Dense trading terminal with single brass accent #d29922 and tabular numerals |
| D-011 | 2026-11-04 | Repo is private and named Project-Vantage (resolves O-4) | keeps code private; 2,000 CI min/month is enough |
| D-012 | 2026-11-04 | Neon region: Singapore; branches main and dev | closest free region to India |
| D-013 | 2026-11-07 | Frontend hosting: Cloudflare Pages instead of Vercel | chosen by Utkrist; no non-commercial limit; same account as the Worker |
| D-014 | 2026-11-09 | Institutional Workstation Layout (persistent Watchlist pane, dockable OMS drawer, 38px command strip) | replaces generic cards with high-density Bloomberg-style workspace and max chart area |
| D-015 | 2026-11-09 | Typography: Trajan Pro 3 / Cinzel for headings, Roboto Slab for body & tabular figures; 0 JetBrains Mono; 0 emojis | authentic institutional aesthetic with strictly aligned numbers |
| D-016 | 2026-11-09 | Backend work redistribution: Utkrist co-owns /bot (WP-10, WP-11, WP-13) | Utkrist completed 100% of /web and authored OpenAPI v0.8.0; parallelizes API/DB construction while Shaan focuses on hosting and Upstox feeds |
| D-017 | 2026-11-10 | Render free rejected as bot host (check 1 NO-GO) | repeat test 1: 16 of 21 wakes; repeat test 2: 0 of 38; Render logs show the container never started (platform side) |
| D-018 | 2026-11-10 | Bot host must need no card; paid VPS deferred | no card is available to Shaan; replacement is tested with the same hello service and Worker pings |
| D-019 | 2026-11-12 | FINAL: bot host = Railway free, Singapore, Serverless on; Cloudflare Worker stays the scheduler and watchdog | hello test 1: 35 of 36 cold wakes; overnight extension 25 of 25; per-minute market day 408 of 408 first-try, no 429, service never slept, $0.0038 for the day (about 37 MB, 0.1% vCPU); 12 Nov morning cold wake 1.33 s first try; cost target for the real bot about 250 MB RSS and 0.05 vCPU (about $0.76 a month) to fit the $1 credit; fallback Vercel Hobby serverless |
| D-020 | 2026-11-11 | Trading style: intraday primary with a configurable forced square-off (intraday.squareoff_time, default 15:10 IST; intraday.carry_to_swing_enabled false); swing holds ship off (swing.enabled false) until intraday has run clean; swing max hold 10 days | stops cap losses; carrying overnight adds gap risk the intraday rules were not tested for; WP-82 compares square-off against carry; the earnings blackout must cover the whole planned swing hold |
| D-021 | 2026-11-11 | Decisions on 5-minute bar closes by default; the 1-minute tick builds bars and checks stops, targets, risk and square-off; strategy.decision_timeframe configurable (1m or 5m) and the 2-year 1-minute backtest decides | finer data is not better after costs; more trades pay more costs; 1-minute exits are already precise |
| D-022 | 2026-11-11 | Paper capital INR 1,00,000 for the default paper profile plus a second paper profile at the real live amount (decided under O-8); each profile has its own capital, sizing, positions, orders and trades; signals computed once | paper results should mirror live size; fixed costs weigh far more at small capital |
| D-023 | 2026-11-12 | Paper broker core rules (bot/app/paper): decisions execute on the next 1-minute bar (no lookahead); market orders fill at the open with 5 bps adverse slippage (setting); limit and target fills need a one-tick trade-through (setting); a stop and target hit on the same bar exit at the stop unless the bar gaps open through the target; no leverage (a new position needs cash for its full turnover plus fees); one position per symbol and horizon, no scale-in; stop and target required; money in integer paise; charges per the verified Upstox schedule, rounded half-up per component | pessimistic fills keep paper results from flattering the strategy; slippage and the trade-through rule are settings so WP-82 can test sensitivity |

## 6. OPEN DECISIONS / QUESTIONS
| ID | Question | Recommendation | Owner | Due |
|----|----------|----------------|-------|-----|
| O-1 | Trading style: long-only intraday + swing (max 5 days); paper-only intraday shorts with forced square-off? | RESOLVED 2026-11-11 (D-020): intraday primary, configurable square-off, swing off until intraday runs clean, max hold 10 days | shaan | done |
| O-2 | Decision timeframe: evaluate on 5-minute bar closes, tick every minute | RESOLVED 2026-11-11 (D-021): 5-minute closes by default, decision_timeframe configurable | shaan | done |
| O-3 | Virtual capital for paper trading | RESOLVED 2026-11-11 (D-022): INR 1,00,000 for the default paper profile, plus a second profile at the real live amount (set under O-8) | shaan | done |
| O-4 | Repo visibility | RESOLVED 2026-11-04: private (D-011) | both | done |
| O-5 | Frontend visual direction and type pairing | Direction A adopted (Warm Amber Terminal) | utkrist | done |
| O-6 | Historical intraday depth available free for the backtest | RESOLVED 2026-11-09 (check 12): 1m, 5m, 15m from 2022-01-03 (about 4.8 years), 30-day per-request cap; RELIANCE and the 50-symbol scan only | shaan | done |
| O-7 | Static IP source for live orders (free-tier VM with card, home static IP, paid proxy, small VPS) | decide after week-0 checks; no card available (D-018); Railway free has no static IP as far as known, so this stays open | shaan | before WP-90 |
| O-8 | Live starting capital, caps and stop conditions (also sets the second paper profile's amount) | write down before WP-96; a combined INR 5,000 was raised: estimated fixed costs about 0.27% (intraday) and about 1.6% (delivery) per round trip on INR 5,000, and the 0.25% pilot risk cap would be below the fees, so that size suits a plumbing pilot, not earning; charges verified 2026-11-12 (section 8): intraday round trip INR 82.88 on INR 1,00,000 (0.083%) and INR 56.14 on INR 25,000 (0.22%); the seeded live_pilot amount of INR 25,000 is a placeholder until this is decided | shaan | before WP-96 |
| O-9 | Bot host after Render free was rejected (D-017), no card available (D-018) | RESOLVED 2026-11-12 (D-019 final): Railway free; market-day run and the 12 Nov morning wake passed; checks 3, 4, 5, 8, 16 still to run from Railway once a bot Dockerfile exists; fallback Vercel Hobby serverless or a paid host (needs UPI or netbanking) | shaan | done |

## 7. BLOCKERS
- Bot deploy needs WP-12 and WP-20 plus a Dockerfile; checks 3, 4, 5, 8, 16 then run from Railway. The desk checks continue.
- The tick engine (WP-12) cannot persist paper fills until Utkrist's WP-22 persistence adapter (WP-22b) exists; WP-12 can start against PaperAccount and its snapshot meanwhile.

## 8. ENVIRONMENT AND CONFIG FACTS (no secrets)
- Env var names used: DATABASE_URL, TICK_HMAC_SECRET, APPROVAL_HMAC_SECRET, SESSION_SECRET, ADMIN_PASSWORD_HASH, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TELEGRAM_WEBHOOK_SECRET, TELEGRAM_ALLOWED_USER_IDS, UPSTOX_ANALYTICS_TOKEN, UPSTOX_TOKEN_EXPIRY, GEMINI_API_KEY, GROQ_API_KEY, CF_AI_TOKEN, OPENROUTER_API_KEY, ALLOWED_ORIGINS, VITE_API_BASE (Phase 9 only: UPSTOX_API_KEY, UPSTOX_API_SECRET, UPSTOX_REDIRECT_URI, GATEWAY_URL, GATEWAY_HMAC_SECRET, LIVE_BUILD_ENABLED=false)
- Neon: project "Project Vantage", region Singapore, branches main (prod) and dev
- Telegram bot username: Project_Vantage_Bot
- Render: Google-login account; GitHub access limited to Project-Vantage; throwaway service vantage-spike-hello (Docker, built from main, Singapore); rejected in D-017, delete it
- Railway: GitHub login, trial then Free plan ($1/month credit, 0.5 GB RAM, 1 vCPU; per-second usage billing at about $0.000231 per GB-minute memory and $0.000463 per vCPU-minute); throwaway service project-vantage-hello (Docker, root infra/spike/hello, Singapore, Serverless on, PORT=10000, domain project-vantage-hello.up.railway.app); measured: sleeps about 6-10 min after a request, cold wake 1.1-2.3 s as seen by the Worker, warm responses 200-550 ms; Usage after the 11 Nov market day: $0.0081 total (memory 31.75 GB-min $0.0073, CPU 1.59 vCPU-min $0.0007, egress 0); the 11 Nov market day (408 per-minute pings, service never slept) cost about $0.0038, about 37 MB average memory and about 0.1% of a vCPU; Usage 11 Nov 03:30 UTC baseline: $0.0043 for about 20 h (memory 16.39 GB-min $0.0038, CPU $0.0005, egress 0); one 429 seen at 14:40 UTC on 2026-11-10; Railway log timestamps are batched so use the Worker latencies for wake time; Railway cron has a 5-minute minimum so it does not replace the Cloudflare cron
- Host options researched 2026-11-09 (no card): Hugging Face Docker Spaces now paid (July 2026); Back4App free container reportedly 60 min per deploy (vendor blog, unverified); Cloudflare Workers Free cannot host the bot (10 ms CPU, 50 subrequests); Vercel Hobby serverless is the fallback (non-commercial terms, stateless redesign)
- Cloudflare: account on Workers & Pages; Pages project serves the web app; Workers AI token and account ID obtained; spike Worker vantage-spike-cron (TARGET_URL is the Railway hello service; per-minute cron since 11 Nov: "25-59 3 * * MON-FRI", "* 4-9 * * MON-FRI", "0-30 10 * * MON-FRI" in UTC; set crons = [] after the 12 Nov run), KV namespace PINGS (keys p:YYYY-MM-DDTHH:MM with metadata s, ms, a, l), secret REPORT_TOKEN; wrangler on the laptop can lose its login (Authentication error 10000): run npx wrangler logout then npx wrangler login; run kv commands from infra/spike/worker or pass --namespace-id and --remote (current wrangler reads local data without it)
- Upstox history: GET /v3/historical-candle/{instrument_key}/{unit}/{interval}/{to_date}/{from_date}; instrument key = NSE_EQ|ISIN (encode | as %7C); minute data from 2022-01-03; 30-day cap per request for 1m, 5m, 15m (45 days rejected with UDAPI1148); candles come newest first; Python urllib needs a non-default User-Agent (403 otherwise)
- Upstox charges (verified 2026-11-12 at upstox.com/brokerage-charges; the old /chargeslist URL redirects there; NSE equity): intraday brokerage lower of INR 20 or 0.1% per executed order, delivery INR 20 flat per executed order; STT intraday 0.025% on sell, delivery 0.1% on both sides; NSE transaction charge 0.00307% on both sides (from 1 Mar 2026, was 0.00297%); SEBI fee INR 10 per crore on both sides; IPFT about INR 10 per crore (the page contradicts itself, immaterial); stamp duty on buy 0.003% intraday and 0.015% delivery; DP charge INR 20 plus GST per scrip per sell day (delivery only); GST 18% on brokerage, transaction charge, IPFT and the DP charge; the INR 10 API-order brokerage line on the page was valid only to 31 Dec 2025 (recheck before live); Upstox auto square-off costs INR 75 plus GST (our own square-off avoids it); the rates live in bot/app/paper/fees.py (FeeSchedule)
- Windows note: on Shaan's PC use curl.exe -4 and Python with an IPv4-only socket patch (the IPv6 path hangs); use cd /d to change drive
- Market hours (IST): 09:15-15:30 Mon-Fri; tick window 08:55-16:00 IST; cron expressions are in UTC; in 1m data the 15:15-15:29 candles are flat with zero volume and the 15:29 candle carries the closing volume; NSE weekday holidays still ahead in 2026: 24 Nov (Guru Nanak Jayanti), 25 Dec (Christmas)
- LLM free-tier limits observed 2026-11-04 (volatile; re-verify in WP-01):
  - Gemini: 3.1 Flash Lite and 3.5 Flash Lite = 15 RPM, 250K TPM, 500 RPD (bulk news scoring). Full Flash models (2.5, 3, 3.6, 3.8) = 5 RPM, 250K TPM, 20 RPD (reserve for earnings extraction). Pro models = 0 on free tier.
  - Groq: gpt-oss-120b, gpt-oss-20b, qwen3.8-27b = 30 RPM, 1K RPD, 8K TPM, 200K TPD. 8K TPM means smaller scoring batches (about 8 items) and spaced calls.
  - Cloudflare Workers AI: daily free allowance not shown in dashboard; measure in WP-01.
  - OpenRouter: about 20 RPM and 50 RPD on :free models (from the plan; not re-checked).
- Upstox Analytics Token: read-only, 1-year validity, covers market data and streaming; cannot place, modify or cancel orders. Portfolio and funds read access only with a static IP (not needed before Phase 9).

## 9. REPO MAP (keep current)
Repo: Project-Vantage (private).
- /bot      Python 3.12 FastAPI service (Utkrist & Shaan; control plane, schema 0001-0003, Telegram and LLM gateway merged); /bot/app/paper is the WP-22 paper broker core (pure Python, no DB imports)
- /web      React + TypeScript frontend (Utkrist; screens built on mocks)
- /contract openapi.yaml, mock config (both; changes need both approvals)
- /infra    render.yaml, Cloudflare Worker (wrangler.toml), CI helpers; spike code in /infra/spike (hello, worker)
- /gateway  live execution gateway (Phase 9, separate deployable)
- /docs     STATUS.md, ADRs, runbooks, spike-report.md, WORK_BREAKDOWN.md (stale)
- /scripts  one-off tools (spike_history_depth.py, spike_nifty50_check.py; scratch output in scripts/_scratch, gitignored)

## 10. SESSION LOG (last 10, newest first)
- 2026-11-12 - WP-22 core built and tested (fees verified, slippage, fills, accounting, per-profile account with snapshot and restore, D-023); per-minute market-day run read and the 12 Nov morning wake checked, D-019 final, O-9 resolved; WP-31 and WP-40 confirmed with Utkrist (already merged); STATUS merged with Utkrist's main - claude (shaan)
- 2026-11-11 - WP-01: Railway overnight extension passed (60 of 61, D-019 still provisional); per-minute market-day run started (unread); O-1, O-2, O-3 settled (D-020 to D-022); multi-profile paper accounts and horizon scoped, request sent to Utkrist (schema 0002, config keys, WP-22); STATUS closed out - claude (shaan)
- 2026-11-11 - WP-01: Render free rejected (check 1 NO-GO, D-017); checks 11 and 12 done; check 9 running; Railway hello test passed (35 of 36, D-019 provisional); pulled Utkrist's backend scaffold; backend split recorded (D-016); STATUS closed out - claude (shaan)
- 2026-11-09 - UI overhaul, typography standardization (Trajan Pro 3 + Roboto Slab), WP-95 Live Gateway merged into main via PR #18; WP-64 merged via PR #16; /web 100% complete, lint clean (0 errors) - claude (utkrist)
- 2026-11-08 - WP-01 spike: report skeleton, Render hello service, Cloudflare cron Worker; Render free hung after idle from 5 networks, then woke once at 20:52 UTC; repeat test started; STATUS.md merged with Utkrist's main - claude (shaan)
- 2026-11-04 - WP-00 setup walkthrough - Upstox token, GitHub, Neon, Render, Cloudflare, Telegram bot, 4 LLM keys, Utkrist invited - claude (shaan)
- 2026-11-03 - planning - master plan v1.0 written; STATUS.md created - claude (shaan)

## 11. CONVENTIONS (reminder for Claude)
- Small PRs; one WP per branch named wp-NN-short-name.
- Every risk limit has a test proving it can trigger. Execution accepts only a signed RiskApproval.
- Every tunable value is a config registry entry (schema, default, min, max, unit, description).
- Dates in IST for humans, UTC in storage and cron.
- No secrets in git, logs or this file.
- Live order code exists only in /gateway and /bot/live, behind LIVE_BUILD_ENABLED (default false) and a Telegram-confirmed arm step.
- Name the project "Project Vantage" in every account, service and document.