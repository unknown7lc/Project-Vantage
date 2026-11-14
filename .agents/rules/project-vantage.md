---
trigger: always_on
description: Project Vantage architecture invariants, financial precision rules, cloud budget constraints, and verification standards.
---

## Project Vantage Engineering Rules

- **Financial Precision:** Store all capital, cash, margin, fees, and PnL in exact **64-bit integer paise** (`PAISE_PER_RUPEE = 100`, never floats). Store share prices, stops, and targets as `Decimal` (`Numeric(12, 2)`, aligned to NSE `TICK_SIZE = Decimal("0.05")`). `trades.realized_pnl_paise` is **net of fees** (`gross = realized + fees_paise`).
- **Functional Core / Persistence Boundary:** `bot/app/paper/` must remain 100% pure Python (zero SQLAlchemy, FastAPI, network, or wall-clock imports). All database persistence maps through `PostgresAccountStore` (`bot/app/paper_store.py`) in a single ACID transaction (`paper_account_state` snapshot + ledger tables).
- **Serverless & Free-Tier Guardrails:** Backend runs on Railway Serverless (Singapore, ~1.5s cold wake, sleeps after 6–10 min idle, `<= 250 MB` RSS budget). Never add off-hours polling in `/web` when NSE is closed (`08:55–16:00 IST` tick window). Keep Neon Postgres pool settings compact (`pool_pre_ping=True`, `pool_recycle=240`).
- **Advisory-Only AI & Security:** `bot/app/llm/gateway.py` never places or modifies orders (`0%` trade authority) and enforces `llm.daily_call_cap` (`<= 60` calls/day). Production Telegram webhooks and operator allowlists (`BOT_ENV=prod`) fail closed, `sensitive` config mutations require Telegram 2FA (`/confirm`), and `httpx`/`httpcore` loggers stay at `WARNING`.
- **Contract & Config Parity:** Keep `contract/openapi.yaml`, `contract/CHANGELOG.md`, `bot/app/config_seed.py`, and `web/src/mocks/fixtures.ts` synchronized. Never re-introduce removed legacy keys such as `execution.intraday_squareoff_time` (use `intraday.squareoff_time`).
- **Verification Standard:** Every limit, cap, or security check must have a test proving it triggers. Before closing work, run backend `pytest` and `ruff check .` in `bot/`, and `npm run build && npm run lint` in `web/`.

