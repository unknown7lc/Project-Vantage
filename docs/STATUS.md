# PROJECT VANTAGE - PROJECT STATUS

> Paste this whole file at the start of every new Claude chat. Keep it under ~250 lines.
> Last updated by: Shaan (Claude) on 2026-11-11

## How Claude should use this file
1. Treat this file as the current truth about the project. Plan details live in the Master Plan PDF (WP IDs match).
2. Do not assume file contents. Ask for exact paths and line ranges; I will run the read via the filesystem MCP.
3. Edit only your owner's section (Bot = Shaan, Web = Utkrist). Shared sections: append, never rewrite.
4. At the end of a session, output a ready-to-paste patch for this file (changed sections only).
5. Never write secrets, tokens or keys here. Names of env vars only.
6. Work step by step: give one step, wait for my confirmation, then give the next.

## 0. Snapshot (shared - update every session)
- Phase: 0 - Verify and bootstrap (web done on mocks; bot scaffold merged) | Next milestone: M1 "Alpha" (target week 6)
- Overall health: AMBER - WP-01 spike: Render free rejected (check 1 NO-GO); Railway free passed the hello test (35 of 36 wakes), provisional host pending the market-day run (O-9); checks 11 and 12 done, check 9 running; bot deploy waits for Railway confirmation
- Bot mode: PAPER (live is locked until the Phase 9 gates pass; live code lives only in /gateway)
- URLs: bot API: (none yet) | web: https://project-vantage.pages.dev | worker: spike only (vantage-spike-cron) | host test: https://project-vantage-hello.up.railway.app (throwaway)
- Last market-day tick OK: n/a | Missed ticks, last 5 trading days: n/a
- Free-tier meters (estimates): Railway about $0.0025 of the $1/month credit used (hello test, 12 h) | Neon CU-h 0/100 | Neon storage 0/0.5 GB | LLM calls/day 0
- Naming: everything is called "Project Vantage". Where spaces are not allowed (repo, service slugs, URLs) use "Project-Vantage".

## 1. Work packages (owner edits only own rows)
State: todo | doing | review | done | blocked

| WP | Title | Owner | State | Notes / PR |
|----|-------|-------|-------|------------|
| WP-00 | Accounts and secrets (GitHub, Render, Neon, Cloudflare, Vercel, Telegram, LLM keys, Upstox developer app + Analytics Token) | both | review | Shaan's side done 2026-11-04; Utkrist's GitHub and Cloudflare Pages are in use; confirm with Utkrist, then close |
| WP-01 | Free-tier verification spike (Section 14 of plan) | shaan | doing | branch wp-01-spike-results; done: checks 1 (Render NO-GO), 11, 12; running: check 9 (read after 16 Nov) and the Railway overnight extension (O-9); partial: check 2; remaining: 3-8, 10, 13-19 (3, 4, 5, 8, 16 must run from the Railway service); see docs/spike-report.md |
| WP-02 | Repo skeleton, CI, hello-world deploys | both | done | web live on Cloudflare Pages: https://project-vantage.pages.dev; bot deploy pending Railway confirmation (O-9) |
| WP-03 | Contract v0 (OpenAPI) + mock server | both | done | /contract/openapi.yaml v0.8.0, typed mock fixtures and UI client fully integrated |
| WP-10 | DB schema v1 + migrations | utkrist | done | Neon PostgreSQL tables (ticks, candles_1m, orders, positions, trades, config_registry, audit_log) + Alembic 0001 migration merged via PR #19 |
| WP-11 | Control plane, config registry, audit, auth | utkrist | done | FastAPI endpoints (/api/v1/health, /config, /status, /audit), Pydantic schemas from openapi.yaml v0.9.0, admin key auth merged via PR #19 |
| WP-12 | Tick framework, locks, calendar | shaan | todo | |
| WP-13 | Telegram skeleton (send, webhook, allowlist) | utkrist | review | Telegram dispatcher, webhook receiver, operator allowlist, /status, /kill, /resume, 2FA drills (branch wp-13-telegram-bot) |
| WP-14 | Design system + app shell | utkrist | done | Direction A tokens, AppHeader, NavigationBar, DenseTable, StatCard, PnlDisplay, Views merged |
| WP-15 | Overview + Health screens (mock data) | utkrist | done | Executive KPIs, IST Session Timeline, Quick Square-off, Free-Tier Quota Grid, and Live SSE Telemetry Stream (/api/v1/stream) v0.6.0 |
| WP-20 | Data adapter (Upstox Analytics Token), rate limits, expiry warning | shaan | todo | |
| WP-21 | Bars, indicators, NIFTY50 universe | shaan | todo | |
| WP-22 | Paper broker, fees, slippage, accounting | shaan | todo | |
| WP-23 | Strategy engine v1 + decision journal | shaan | todo | |
| WP-24 | Historical backfill + backtest data archive | shaan | todo | start early; chunks of 30 days or less, keys NSE_EQ\|ISIN (check 12) |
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
| WP-64 | UI polish, accessibility, performance | utkrist | done | Mobile phone responsiveness, touch targets, terminal keyboard shortcuts (1-9, Esc, ?/h cheat sheet modal), focus rings & high-contrast tuning |
| WP-70 | Burn-in monitoring + weekly review | both | todo | |
| WP-80 | Backtest harness (same code path) | shaan | todo | |
| WP-81 | Backtest data prep (2y NIFTY50, costs, adjustments) | shaan | todo | TMPV history before 2025-10-14 is not demerger-adjusted; get historical NIFTY 50 membership (survivorship) |
| WP-82 | Backtest runs + walk-forward + sensitivity | shaan | todo | |
| WP-83 | Backtest Lab screen + report | utkrist | done | Backtest Lab, Equity Curve vs NIFTY Benchmark, Underwater Drawdown, Monthly Heatmap, Monte Carlo 1000-run bands, Parameter Sensitivity & Trade Log (OpenAPI v0.7.0) |
| WP-84 | Go/no-go review document | both | todo | |
| WP-90 | Static IP solution (decide O-7, register with Upstox) | shaan | todo | |
| WP-91 | Daily Upstox order-token flow (request + phone approval + webhook) | shaan | todo | |
| WP-92 | Execution gateway + UpstoxBroker | shaan | todo | |
| WP-93 | Live safety layer (caps, kill switch, reconciliation) | shaan | todo | |
| WP-94 | Sandbox + shadow-mode testing | shaan | todo | |
| WP-95 | Live control screens | utkrist | done | Live Execution Gateway Control Screen, Phase 9 locked gates strip (10 gates), daily Upstox 2FA order token flow, static IP heartbeat (203.0.113.42), 3-way broker OMS reconciliation, and 3-step armed switch (OpenAPI v0.8.0) merged via PR #18 |
| WP-96 | Go-live review (gates in plan 15.5) | both | todo | |
| WP-97 | Staged live pilot | both | todo | |

## 2. BOT - owner: Shaan (updated by Shaan's Claude)
### Current focus
- WP-01 spike. Confirm Railway as the bot host (overnight read, per-minute market-day run, checks 3, 4, 5, 8, 16 from the Railway service), continue Section 14 checks; then WP-12 (tick loop) and WP-20 (Upstox feed) with Utkrist. Settle O-1, O-2, O-3.
### Done recently (last 5)
- 2026-11-10 O-9 Railway hello test 1 passed the pre-set rule: 36 pings (07:20-19:00 UTC, every 20 min, Serverless on, Singapore), 35 woke on the first attempt in 1.1-2.0 s (median about 1.4 s, every ping a cold start); 1 failure at 14:40 UTC (429 on all 6 attempts, no log lines in that window so the container never started, next ping fine). Cost for about 12 h: $0.0025 (memory $0.0022, CPU $0.0003, egress 0). Rough estimate for the real bot awake only in market hours: $0.5-1.5 a month against the $1 credit (thin; dashboard and Telegram traffic also wake it). Overnight extension left running.
- 2026-11-10 Render free rejected as bot host (check 1 NO-GO). Repeat test 1 (old service, 21 pings, 08 Nov 21:20 - 09 Nov 04:00 UTC): 16 woke (76%), 5 never started (Render logs show no container start). Repeat test 2 (new Singapore service from main, 38 pings, 09 Nov 17:00 - 10 Nov 05:20 UTC): 0 woke. Not an app fault.
- 2026-11-09 Checks 11 and 12 done. Upstox v3 historical candles (1m, 5m, 15m) from 2022-01-03; 30-day per-request cap (45 days rejected, UDAPI1148); keys NSE_EQ|ISIN work for all 50 NIFTY names; splits and bonuses adjusted (Reliance bonus smooth); TMPV demerger 2025-10-14 not adjusted (-40.2%); dividends untested; 15:15-15:29 candles are flat with zero volume and the 15:29 candle holds a closing-volume spike.
- 2026-11-09 Check 9 started: .github/workflows/spike-schedule.yml (every 30 min) on main, first manual run green; read after 16 Nov (about 340 CI minutes per week).
- 2026-11-09 Host research for O-9 (no card available): Hugging Face Docker Spaces now paid (July 2026); Back4App free container reportedly 60 min per deploy (vendor blog, unverified); Cloudflare Workers Free cannot host the bot (10 ms CPU, 50 subrequests); Railway cron has a 5-minute minimum so it cannot replace the Cloudflare cron; Vercel Hobby serverless kept as fallback (non-commercial terms, stateless redesign).
### Next 3 actions
1. Read the Railway overnight extension: `npx wrangler kv key list --binding PINGS --remote` from infra/spike/worker (if wrangler says Authentication error, run `npx wrangler logout` then `npx wrangler login`); count pings from 2026-11-10T19:20 UTC; look for a repeat of the 429 or any failure streak; read Railway Usage in dollars after 24 h; then set crons = [] in wrangler.toml and deploy.
2. Confirm O-9: per-minute market-day run on Railway (check 2, warm behavior, dollars; cron expressions in UTC for 03:25-10:30, Mon-Fri, on a trading day), then checks 3, 4, 5, 8, 16 from the Railway service (the bot has no Dockerfile yet); write D-019 as final. If Railway fails, test the Vercel Hobby hello service or reopen a paid host (needs UPI or netbanking). Desk checks 10, 13-15, 17-19 in between; read check 9 after 16 Nov.
3. Settle O-1 (trading style), O-2, O-3 (recommendations in section 6), then start WP-12 and WP-20 with Utkrist (TickRun, SystemState.halted); consider asking Utkrist to take WP-22 or WP-30.
### Known issues / tech debt
- All secrets currently live in a private note, not in platform settings (fix in WP-02).
- Spike leftovers to delete or rotate: Render service vantage-spike-hello (rejected, delete it), Railway service project-vantage-hello (keep until O-9 is final), Cloudflare Worker vantage-spike-cron (cron every 20 min for the Railway extension; set crons = [] after), KV namespace PINGS (7-day TTL), secret REPORT_TOKEN, GitHub Actions workflow spike-schedule.yml (delete after the 16 Nov read), scripts/spike_history_depth.py and scripts/spike_nifty50_check.py (keep or move into WP-24).
- The Worker /report fire_rate_pct assumes one ping per minute, so it is meaningless at a 20-minute cadence.
- WORK_BREAKDOWN.md is stale (still lists Shaan scaffolding WP-10 and Utkrist starting WP-45); STATUS.md wins.
- Cloudflare Workers AI free daily limit not shown in the dashboard; measure in WP-01.
### Key files to read first
- docs/spike-report.md, scripts/spike_history_depth.py, scripts/spike_nifty50_check.py, infra/spike/hello (Dockerfile, main.py), infra/spike/worker (wrangler.toml, src/index.js)

## 3. WEB & BOT API - owner: Utkrist (updated by Utkrist's Claude)
### Current focus
- Completed WP-10 & WP-11 (merged to main via PR #19). Completed WP-13 (Telegram Bot Skeleton & Webhook Dispatcher) on branch `wp-13-telegram-bot` with 34 tests passing and 0 warnings.
### Done recently (last 5)
- 2026-11-09 Completed WP-13: Telegram webhook receiver (/api/v1/telegram/webhook), secret token verification, operator user-id allowlist, /status, /kill emergency circuit breaker, /resume, /pending, /confirm 2FA approval drill, inline keyboard buttons, and 9 unit tests
- 2026-11-09 Merged PR #19: WP-10 PostgreSQL Schema v1 & WP-11 FastAPI Control Plane into main (31 files, 25 tests, GitHub Actions CI)
- 2026-11-09 Backend work redistribution agreed with Shaan: Utkrist takes WP-10, WP-11, WP-13; Shaan focuses on WP-01 (spike/host), WP-12 (tick loop), and WP-20 (Upstox feed)
- 2026-11-09 Merged PR #18: Institutional Workstation Redesign & Typography Overhaul (Trajan Pro 3 / Cinzel headings, Roboto Slab body & tabular nums, 0 emojis, dockable OMS drawer, persistent watchlist, Figma tokens/SVG)
- 2026-11-09 Completed WP-95: Live Execution Gateway Control Screen, Phase 9 locked gates strip (10 gates), daily Upstox 2FA order token flow, static IP heartbeat (203.0.113.42), 3-way broker OMS reconciliation, and 3-step armed switch (v0.8.0)
### Next 3 actions
1. Open PR for branch `wp-13-telegram-bot` and review with Shaan.
2. Coordinate with Shaan on WP-12 (tick loop) integration with `TickRun` and `SystemState.halted` checks.
3. Test against live Neon PostgreSQL connection string and register Upstox developer redirect URI.
### Known issues / tech debt
- (none - all 34 tests passing, ruff lint clean)
### Key files to read first
- bot/app/telegram_service.py
- bot/app/telegram_client.py
- bot/tests/test_telegram.py
- contract/openapi.yaml
- bot/README.md

## 4. CONTRACT AND INTEGRATION (shared, append-only, newest first)
Format: YYYY-MM-DD - [contract vX.Y] what changed - who - impact on the other side
- 2026-11-11 - [contract none] bot host (O-9): Railway free passed the hello test (35 of 36 wakes, median 1.4 s) and is the provisional host; it sleeps after about 10 minutes idle and wakes on the next request, and dashboard or Telegram traffic wakes it too (cost). Supersedes the 2026-11-10 note: a stateless redesign is needed only if Railway fails and Vercel is chosen - shaan - bot/web: do not assume a long-lived process between ticks; avoid polling the bot from the dashboard when the market is closed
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
| D-019 | 2026-11-11 | PROVISIONAL (proposed by Shaan's Claude, Shaan to confirm): bot host = Railway free, Singapore, Serverless on; Cloudflare Worker stays the scheduler and watchdog | hello test 1: 35 of 36 cold wakes, median 1.4 s, $0.0025 per 12 h; one 429 with no container start; cost margin vs the $1 credit is thin; fallback Vercel Hobby serverless; final after the market-day run |

## 6. OPEN DECISIONS / QUESTIONS
| ID | Question | Recommendation | Owner | Due |
|----|----------|----------------|-------|-----|
| O-1 | Trading style: long-only intraday + swing (max 5 days); paper-only intraday shorts with forced square-off? | yes as written (plan); alternative from Shaan's Claude: ship swing holds switched off behind a config key until the intraday loop has run clean | shaan | week 1 (overdue) |
| O-2 | Decision timeframe: evaluate on 5-minute bar closes, tick every minute | yes | shaan | week 1 (overdue) |
| O-3 | Virtual capital for paper trading | INR 10,00,000 (editable; needs a new config key) | shaan | week 1 (overdue) |
| O-4 | Repo visibility | RESOLVED 2026-11-04: private (D-011) | both | done |
| O-5 | Frontend visual direction and type pairing | Direction A adopted (Warm Amber Terminal) | utkrist | done |
| O-6 | Historical intraday depth available free for the backtest | RESOLVED 2026-11-09 (check 12): 1m, 5m, 15m from 2022-01-03 (about 4.8 years), 30-day per-request cap; RELIANCE and the 50-symbol scan only | shaan | done |
| O-7 | Static IP source for live orders (free-tier VM with card, home static IP, paid proxy, small VPS) | decide after week-0 checks; no card available (D-018); Railway free has no static IP as far as known, so this stays open | shaan | before WP-90 |
| O-8 | Live starting capital, caps and stop conditions | write down before WP-96 | shaan | before WP-96 |
| O-9 | Bot host after Render free was rejected (D-017), no card available (D-018) | PROVISIONAL Railway free (D-019): hello test 1 passed (35 of 36, median 1.4 s). Confirm with the overnight extension, a per-minute market-day run (dollars, 429 recurrence) and checks 3, 4, 5, 8, 16 from Railway; fallback Vercel Hobby serverless (stateless redesign, non-commercial terms) or a paid host (needs UPI or netbanking) | shaan | week 1 |

## 7. BLOCKERS
- O-9 is provisional: confirm Railway (overnight read, market-day run, checks 3, 4, 5, 8, 16 from Railway) before deploying the bot. The desk checks continue.

## 8. ENVIRONMENT AND CONFIG FACTS (no secrets)
- Env var names used: DATABASE_URL, TICK_HMAC_SECRET, APPROVAL_HMAC_SECRET, SESSION_SECRET, ADMIN_PASSWORD_HASH, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, TELEGRAM_WEBHOOK_SECRET, UPSTOX_ANALYTICS_TOKEN, UPSTOX_TOKEN_EXPIRY, GEMINI_API_KEY, GROQ_API_KEY, CF_AI_TOKEN, OPENROUTER_API_KEY, ALLOWED_ORIGINS, VITE_API_BASE (Phase 9 only: UPSTOX_API_KEY, UPSTOX_API_SECRET, UPSTOX_REDIRECT_URI, GATEWAY_URL, GATEWAY_HMAC_SECRET, LIVE_BUILD_ENABLED=false)
- Neon: project "Project Vantage", region Singapore, branches main (prod) and dev
- Telegram bot username: Project_Vantage_Bot
- Render: Google-login account; GitHub access limited to Project-Vantage; throwaway service vantage-spike-hello (Docker, built from main, Singapore); rejected in D-017, delete it
- Railway: GitHub login, trial then Free plan ($1/month credit, 0.5 GB RAM, 1 vCPU; per-second usage billing at about $0.000231 per GB-minute memory and $0.000463 per vCPU-minute); throwaway service project-vantage-hello (Docker, root infra/spike/hello, Singapore, Serverless on, PORT=10000, domain project-vantage-hello.up.railway.app); measured: sleeps about 6-10 min after a request, cold wake 1.1-2.0 s as seen by the Worker, hello cost $0.0025 per 12 h at about 40% awake; one 429 seen at 14:40 UTC on 2026-11-10; Railway log timestamps are batched so use the Worker latencies for wake time; Railway cron has a 5-minute minimum so it does not replace the Cloudflare cron
- Cloudflare: account on Workers & Pages; Pages project serves the web app; Workers AI token and account ID obtained; spike Worker vantage-spike-cron (TARGET_URL is the Railway hello service; cron every 20 min for the O-9 extension; set crons = [] afterwards), KV namespace PINGS, secret REPORT_TOKEN; wrangler on the laptop can lose its login (Authentication error 10000): run npx wrangler logout then npx wrangler login
- Upstox history: GET /v3/historical-candle/{instrument_key}/{unit}/{interval}/{to_date}/{from_date}; instrument key = NSE_EQ|ISIN (encode | as %7C); minute data from 2022-01-03; 30-day cap per request for 1m, 5m, 15m (45 days rejected with UDAPI1148); candles come newest first; Python urllib needs a non-default User-Agent (403 otherwise)
- Windows note: on Shaan's PC use curl.exe -4 and Python with an IPv4-only socket patch (the IPv6 path hangs); use cd /d to change drive
- Market hours (IST): 09:15-15:30 Mon-Fri; tick window 08:55-16:00 IST; cron expressions are in UTC; in 1m data the 15:15-15:29 candles are flat with zero volume and the 15:29 candle carries the closing volume
- LLM free-tier limits observed 2026-11-04 (volatile; re-verify in WP-01):
  - Gemini: 3.1 Flash Lite and 3.5 Flash Lite = 15 RPM, 250K TPM, 500 RPD (bulk news scoring). Full Flash models (2.5, 3, 3.6, 3.8) = 5 RPM, 250K TPM, 20 RPD (reserve for earnings extraction). Pro models = 0 on free tier.
  - Groq: gpt-oss-120b, gpt-oss-20b, qwen3.8-27b = 30 RPM, 1K RPD, 8K TPM, 200K TPD. 8K TPM means smaller scoring batches (about 8 items) and spaced calls.
  - Cloudflare Workers AI: daily free allowance not shown in dashboard; measure in WP-01.
  - OpenRouter: about 20 RPM and 50 RPD on :free models (from the plan; not re-checked).
- Upstox Analytics Token: read-only, 1-year validity, covers market data and streaming; cannot place, modify or cancel orders. Portfolio and funds read access only with a static IP (not needed before Phase 9).

## 9. REPO MAP (keep current)
Repo: Project-Vantage (private).
- /bot      Python 3.12 FastAPI service (Utkrist & Shaan; control plane and schema scaffolded)
- /web      React + TypeScript frontend (Utkrist; screens built on mocks)
- /contract openapi.yaml, mock config (both; changes need both approvals)
- /infra    render.yaml, Cloudflare Worker (wrangler.toml), CI helpers; spike code in /infra/spike (hello, worker)
- /gateway  live execution gateway (Phase 9, separate deployable)
- /docs     STATUS.md, ADRs, runbooks, spike-report.md, WORK_BREAKDOWN.md (stale)
- /scripts  one-off tools (spike_history_depth.py, spike_nifty50_check.py; scratch output in scripts/_scratch, gitignored)

## 10. SESSION LOG (last 10, newest first)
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