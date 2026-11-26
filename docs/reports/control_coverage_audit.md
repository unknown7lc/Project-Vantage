# WP-60: Control Coverage Audit Report

> **Date:** 2026-11-26  
> **Scope:** `bot/app/config_seed.py`, `bot/app/config_service.py`, `bot/app/api.py`, `bot/app/telegram_service.py`, `web/src/mocks/fixtures.ts`  
> **Automated Test Suite:** `bot/tests/test_control_coverage_audit.py`

## 1. Executive Summary

All **43** configuration keys in `CONFIG_SEED` are:
1. Exposed via `GET /api/v1/config` and `GET /api/v1/config/schema`.
2. Validated strictly on `PUT /api/v1/config/{key}` (`boolean`, `number` with `min`/`max`/`step`, `select` with `options`, `string` non-empty `<= 200` chars) with optimistic concurrency (`expected_version`, `409 Conflict` on stale edits).
3. Enforced by role/channel:
   - **26 `normal` keys** apply immediately (`200 APPLIED`) with an immutable `AuditLog` entry (`config.update`).
   - **17 `sensitive` keys** open a `PENDING` `ConfigChangeRequest` (`202 PENDING_CONFIRMATION`), dispatch a Telegram 2FA approval prompt (`/confirm_<id>` / `/reject_<id>`), and mutate state only after operator confirmation.
4. Present in `web/src/mocks/fixtures.ts` (`43/43` key-name parity).

## 2. Sensitive Key 2FA Coverage

All critical risk caps, strategy master toggles, execution routing, and LLM daily quota caps are guarded at `level="sensitive"`:
- `risk.per_trade_risk_pct`, `risk.max_position_size_pct`, `risk.daily_loss_limit_pct`, `risk.max_drawdown_limit_pct`, `risk.news_shock_window_sec`
- `strategy.trend_breakout.enabled`, `strategy.mean_reversion.enabled`, `strategy.fusion.enabled`, `strategy.fusion.veto_on_negative_news`, `strategy.fusion.veto_on_negative_earnings`, `strategy.earnings_drift.enabled`, `swing.enabled`
- `universe.sector_cap_pct`
- `execution.order_type`, `intraday.squareoff_time`, `intraday.carry_to_swing_enabled`
- `llm.daily_call_cap`

## 3. Discrepancies & Follow-Ups Found During Audit

### 3.1 `CONFIG_SEED` vs `web/src/mocks/fixtures.ts` Metadata Parity
`43/43` key names match, with 3 metadata differences to reconcile with Web:
1. `execution.order_type`: `type="select"` (`options=["LIMIT", "MARKET"]`) in `config_seed.py` vs `type="string"` in `web/src/mocks/fixtures.ts`.
2. `llm.provider_priority`: `level="normal"` in `config_seed.py` vs `level="sensitive"` in `web/src/mocks/fixtures.ts`.
3. `llm.gemini_model`: `level="normal"` in `config_seed.py` (required by `test_llm_gateway.py` dynamic model switching) vs `level="sensitive"` in `web/src/mocks/fixtures.ts`.

### 3.2 Seeded Keys Currently Unconsumed / Reserved in `bot/app/`
- `strategy.mean_reversion.rsi_overbought`: Reserved for future long-exit / short-entry mean-reversion rules (currently entries use `rsi_oversold` and exits use stop/target/time-stop).
- `execution.order_type`: Reserved for Phase 9 live `UpstoxBroker` routing (paper broker fills via `execution.slippage_model_bps`).
- `intraday.carry_to_swing_enabled`: Reserved while `swing.enabled` is `False`.
- `llm.temperature`: Reserved; `LLMGateway` currently uses provider defaults.

### 3.3 Unseeded Optional Runtime Overrides in Strategy Modules
Three optional override keys are read via `.get(..., default)` in strategy modules without UI controls in `CONFIG_SEED` (intentional internal defaults):
- `strategy.earnings_drift.opening_filter_mins` (default `15` in `bot/app/strategy/earnings_drift.py`)
- `strategy.earnings_drift.prefer_swing` (default `False` in `bot/app/strategy/earnings_drift.py`)
- `strategy.fusion.mode` (in `bot/app/strategy/fusion.py`)
