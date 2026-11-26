# Project Vantage — Operations & Disaster Recovery Runbook (WP-62)

> **Mode:** `PAPER` (Live execution locked behind Phase 9 gates)  
> **Host:** Railway Serverless (Singapore, ~1.5s cold wake, 6–10 min idle sleep, `<= 250 MB` RSS)  
> **Database:** Neon PostgreSQL (`0.25 CU`, 5-min autosuspend, `pool_pre_ping=True`, `pool_recycle=240`)  
> **Scheduler:** Cloudflare Worker (`vantage-scheduler`, `:40` wall-clock settle, `08:55–16:00 IST`)  
> **Automated Drill Suite:** `cd bot && .\.venv\Scripts\python.exe -m pytest tests/test_failure_drills.py -v`

---

## 1. Quick Triage Checklist

1. Check `/api/v1/health`:
   - `status: "halted"` -> Kill switch (`system_state.halted=True`) is active. See **Drill 4**.
   - `db_connected: false` -> Neon unreachable or unmigrated (`alembic upgrade head`). See **Drill 3**.
   - `status: "degraded"` during `open`/`closing` -> Last `OK` tick is `> 180s` old (`STALE_TICK_SECONDS`). See **Drill 1**.
2. Check `/api/v1/system/status`:
   - Inspect `missed_ticks_today`, `last_tick_latency_ms`, and `free_tier_meters`.
3. Check Railway Logs & Cloudflare Worker `/report` (`?date=YYYY-MM-DD`).

---

## 2. Failure Drills & Recovery Procedures

### Drill 1: Dropped / Missed Ticks & Scheduler Outage
- **Detection:** `/api/v1/health` returns `status: "degraded"` when `now - last_tick_time > 180s` during `open`/`closing`; `missed_ticks_today` increments in `/api/v1/system/status`.
- **Invariants:**
  - `claim_tick` uses `pg_advisory_xact_lock` + a `RUNNING` row lease (`90s` abandonment timeout) so overlapping ticks record `SKIPPED (overlap)` without corrupting state.
  - `last_bar_ts` cursor only advances on complete, settled bars; missed ticks do not cause duplicate fills.
- **Recovery:**
  1. Verify Cloudflare Worker `vantage-scheduler` cron status and `TICK_HMAC_SECRET` parity.
  2. Trigger a manual signed tick if needed: `python scripts/send_tick.py` (with `TICK_HMAC_SECRET` set).
  3. Confirm `TickRun` logs `status: "OK"` and `missed_ticks_today` stops growing.

### Drill 2: Stale Market Data & Upstox API Failures (`401` / `429` / `5xx` / `503`)
- **Detection:**
  - `POST /api/v1/tick` returns `503` if `UPSTOX_ANALYTICS_TOKEN` is unset.
  - `TickRun` records `FAILED` if `UpstoxBarSource` aborts after retries on `429`/`5xx`.
  - Gate `RC-07` (`risk.quote_freshness_sec = 90`) blocks all new entries if latest bar age exceeds threshold.
- **Invariants:**
  - `UpstoxBarSource` is all-or-nothing: a partial failure aborts the tick before any order is placed or `last_bar_ts` advances.
  - Telegram expiry warnings fire at `30, 14, 7, 3, 2, 1, 0` days before `UPSTOX_TOKEN_EXPIRY`.
- **Recovery:**
  1. If `401 Unauthorized` or expired: generate a new Analytics Token in Upstox Developer Console, update `UPSTOX_ANALYTICS_TOKEN` and `UPSTOX_TOKEN_EXPIRY` (`YYYY-MM-DD`) on Railway, and click **Deploy**.
  2. If transient `429`/`5xx`: wait for next `:40` tick; verify `last_bar_ts` catches up on settled bars.

### Drill 3: Neon PostgreSQL Disconnect / Migration Drift
- **Detection:** `/api/v1/health` returns `db_connected: false, status: "degraded"` (HTTP 200, never 500).
- **Invariants:**
  - Engine uses `pool_pre_ping=True` and `pool_recycle=240` to survive Neon's 5-minute autosuspend.
  - `PostgresAccountStore.save()` commits account snapshot + orders + positions + trades + journal in a single ACID transaction.
- **Recovery:**
  1. Verify Neon project status & `DATABASE_URL` (`postgresql+psycopg://...`).
  2. If `system_state` or `tick_runs` is missing after a schema change, run:
     ```cmd
     cd bot && .venv\Scripts\alembic upgrade head
     ```
  3. Re-check `/api/v1/health` -> `db_connected: true`.

### Drill 4: Emergency Halt (`Telegram /kill`) & Safe Recovery (`/resume`)
- **Trigger:** Operator sends `/kill` from an allowlisted Telegram user ID (`TELEGRAM_ALLOWED_USER_IDS`), or `BOT_ENV=prod` fail-closed security triggers.
- **Invariants:**
  - `SystemState.halted` flips to `True`.
  - `/api/v1/health` immediately reports `status: "halted"`.
  - `handle_tick` passes `halted=True` to `run_tick`, which refuses new entries while preserving existing state.
  - `RiskEngine` blocks all new orders when `halted=True`.
- **Recovery:**
  1. Diagnose root cause via `/positions`, `/risk`, `/audit`, and Railway logs.
  2. Confirm market data & DB health are green.
  3. Send `/resume` from an allowlisted Telegram operator account.
  4. Verify `/api/v1/health` returns `status: "ok"` and `AuditLog` records the resume event.

### Drill 5: Autonomous Risk Circuit Breakers (`RC-05`, `RC-06`, `RC-09`, `RC-10`, `RC-11`)
- **`RC-05` Daily Loss Breaker (`risk.daily_loss_limit_pct`):** Scoped to current IST session (`closed_at >= ist_midnight`). Resets automatically next trading day.
- **`RC-06` Max Drawdown Breaker (`risk.max_drawdown_limit_pct`):** Peak-to-trough equity drawdown. Requires operator review + `/resume` or capital reset.
- **`RC-09` Earnings Blackout (`universe.earnings_blackout_days`):** T-1 pre-announcement + post-earnings negative cool-off. Lifts automatically after window expires or positive report extraction.
- **`RC-10` News-Shock Breaker (`risk.news_shock_window_sec`):** Freezes longs on adverse high-materiality news; lifts automatically after lookback window.
- **`RC-11` Strategy Cooldown (`risk.strategy_cooldown_losses`):** Scoped to current IST session per strategy; resets next trading day.

### Drill 6: Free-Tier Quota Alarms (70% Warning / 90% Critical)
- **Detection:** `bot/app/quota_meters.py` evaluates `render_hours` (`750h/mo`), `neon_cu_hours` (`100 CU-h/mo`), and `llm_calls` (`llm.daily_call_cap`, default `60/day`) on every tick and dispatches deduplicated Telegram alerts at `>=70%` and `>=90%`.
- **Recovery:**
  1. If `llm_calls` hits >=90%: verify `llm.cache_enabled=True`, batch news scoring (`batch_size=15`), or lower `llm.daily_call_cap`.
  2. If `render_hours` or `neon_cu_hours` hits >=70%: verify off-hours web polling is disabled (`08:55–16:00 IST` only) and no runaway cron loops are running.
