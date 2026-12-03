# WP-63: End-to-End Security Review & Hardening Report

> **Date:** 2026-12-03  
> **Scope:** `/bot` FastAPI control plane, `/bot/app/tick_api.py`, `/bot/app/risk/hmac.py`, `/bot/app/telegram_service.py`, `/bot/app/llm/gateway.py`, `/web/public/_headers`, `contract/openapi.yaml` (`v0.10.14`)  
> **Automated Verification Suite:** `bot/tests/test_security_review.py` + `bot/tests/test_rate_limit.py` + `bot/tests/test_control_coverage_audit.py`

---

## 1. Scope & Threat Model
Project Vantage exposes a public read-only dashboard on Cloudflare Pages (`https://project-vantage.pages.dev`) backed by a Railway Serverless FastAPI service (`https://project-vantage-production.up.railway.app`) and a Cloudflare Cron Worker (`vantage-scheduler`). Key threat vectors reviewed:
1. Unauthenticated abuse of mutating or LLM-quota-consuming REST endpoints.
2. Brute-force attacks on `ADMIN_PASSWORD_HASH` or rate-limit bypass via `X-Forwarded-For` header spoofing.
3. Forged or replayed scheduler `/tick` requests, Telegram webhook spoofing, or unauthorized Telegram commands.
4. Forged/expired `RiskApproval` execution bypass or LLM prompt/order authority escalation.
5. Memory-exhaustion payloads against Railway Serverless (`<= 250 MB` RSS budget).
6. Secret leakage via git, logs, OpenAPI docs, or browser headers.

---

## 2. Security Controls Audit Matrix

| Surface | Control | Status | Evidence / Notes |
|---|---|---|---|
| **Admin Bearer Auth** | `scrypt` (`N=16384, r=8, p=1`) + `hmac.compare_digest` (`bot/app/security.py`) | PASS | Fails closed (`503` unset, `401` invalid/malformed hash) |
| **Mutating API Routes** | `require_admin` on all `/api/v1/` `POST`/`PUT`/`PATCH`/`DELETE` routes except HMAC/secret webhooks | PASS | Verified automatically across `app.routes` in `test_security_review.py` |
| **Rate Limiting** | 5 failed auth attempts/min (`429`) + 300 req/min HTTP burst (`429`) using rightmost `X-Forwarded-For` | PASS | Spoofed left-side IPs cannot bypass (`bot/app/rate_limit.py`) |
| **Scheduler `/tick`** | `HMAC-SHA256("<ts>.<body>")` with `±90s` replay window (`bot/app/tick_auth.py`) | PASS | Fails closed (`503` unset, `401` invalid/stale) |
| **Telegram Webhook & 2FA** | Secret header (`X-Telegram-Bot-Api-Secret-Token`), `allowed_telegram_users`, `/confirm` 2FA for 17 sensitive keys | PASS | Empty allowlist & missing webhook secret fail closed in `BOT_ENV=prod` |
| **Execution / `RiskApproval`** | HMAC-SHA256 signed `RiskApproval` (`30s` TTL) enforced by `PaperBroker`; prod warning if `APPROVAL_HMAC_SECRET` unset | PASS | Warns once in `BOT_ENV=prod` when unset (`bot/app/risk/hmac.py`) |
| **LLM Advisory Boundary** | `0%` order authority; `llm.daily_call_cap <= 60`; `httpx`/`httpcore` loggers pinned to `WARNING` | PASS | Prevents Telegram bot token URLs in logs (`bot/app/main.py`) |
| **Payload Size Bounds** | `EarningsExtractRequest` bounded (`text <= 500KB`, `pdf_base64 <= 4MB`, `xbrl_xml <= 1MB`) | PASS | Protects Railway `<= 250 MB` RSS budget (`bot/app/schemas.py`) |
| **API & Web Headers** | API: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store`; Web: strict CSP in `web/public/_headers`; Swagger/OpenAPI disabled in `prod` | PASS | Verified on `/api/v1/health` and `/api/docs` in `BOT_ENV=prod` |
| **Secrets Hygiene** | Zero hardcoded API keys, tokens, or passwords in git | PASS | Pattern scan clean across `bot/`, `web/`, `scripts/`, `docs/` |

---

## 3. Findings Remediated in WP-63
1. **Unauthenticated Quota/DB-Mutating POST Endpoints (`bot/app/api.py`):** Locked `POST /api/v1/news/fetch`, `POST /api/v1/news/score`, `POST /api/v1/earnings/detect`, and `POST /api/v1/earnings/extract` behind `Depends(require_admin)`.
2. **`X-Forwarded-For` Spoofing Risk (`bot/app/rate_limit.py`):** Switched `get_client_ip` from leftmost (`parts[0]`) to rightmost (`parts[-1]`) non-empty `X-Forwarded-For` entry so rotating forged client headers cannot evade the 5/min auth lockout or 300/min HTTP rate limiter.
3. **Unbounded Extraction Payloads (`bot/app/schemas.py`):** Added strict `max_length` constraints on `EarningsExtractRequest` (`text`, `pdf_base64`, `xbrl_xml`, `ticker`, `quarter`).
4. **Malformed `ADMIN_PASSWORD_HASH` Handling (`bot/app/security.py`):** Caught `ValueError` on `bytes.fromhex(salt_hex)` so malformed hashes return `False` (`401`) instead of raising HTTP `500`.
5. **Missing API Security Headers (`bot/app/main.py`):** Applied `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Cache-Control: no-store` (for `/api/v1/*`) across normal and `429` middleware responses.
6. **Prod `APPROVAL_HMAC_SECRET` Visibility (`bot/app/risk/hmac.py`):** Added a one-time `WARNING` log in `BOT_ENV=prod` when `APPROVAL_HMAC_SECRET` is unset (preserving tick continuity until configured in Railway).

---

## 4. Remaining Operator Action Items (Platform Settings)
1. **Railway (`project-vantage-bot`):** Set a dedicated `APPROVAL_HMAC_SECRET` (`python -c "import secrets; print(secrets.token_hex(32))"`) and rotate `ADMIN_PASSWORD_HASH` (`python -m app.security hash`) if not yet rotated.
2. **Railway CORS:** Confirm `ALLOWED_ORIGINS` matches `https://project-vantage.pages.dev` (no wildcard `*`).
3. **Cloudflare Pages:** Confirm `VITE_API_BASE` points to `https://project-vantage-production.up.railway.app` and verify Operator Unlock + `/api/docs` 404 in production.
