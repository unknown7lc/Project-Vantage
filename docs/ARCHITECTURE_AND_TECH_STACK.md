# Project Vantage — Architecture, Tech Stack & Fundamentals Guide

> [!NOTE]
> This guide is written as a self-contained engineering textbook for **Project Vantage** (as of commit `f03a262` on `main`). It explains **how every layer works**, the **computer science and financial fundamentals** behind each mechanism, and **why each technology was chosen over alternatives**.

---

## 1. High-Level Architecture & System Philosophy

Project Vantage is an autonomous, paper-first NSE equity trading system designed around four strict engineering constraints:

1. **Zero-idle-cost serverless execution:** Runs on free/hobby-tier infrastructure without staying warm 24/7.
2. **Deterministic trading, AI-assisted context:** Deterministic math and explicit risk rules decide every trade; LLMs never place orders and only enrich news sentiment or earnings context inside strict quota limits.
3. **Backtest-live parity:** The exact same accounting, fill, slippage, and fee rules execute during historical simulation and live minute-by-minute paper trading.
4. **Defense-in-depth safety:** Financial precision avoids floating-point drift, sensitive config mutations require two-factor confirmation via Telegram, and production auth fails closed.

### System Topology

```mermaid
flowchart LR
    Operator["Operator (Browser / Telegram App)"]
    Web["Frontend Workstation (React 19 + Vite + Lightweight Charts)"]
    Cron["Cloudflare Worker (1-Min Market Cron)"]
    Bot["Backend API and Engine (FastAPI + Python 3.12 on Railway)"]
    DB["Primary Database (Neon PostgreSQL + Alembic)"]
    TG["Telegram Bot API (Webhook + Inline 2FA)"]
    LLM["Free-Tier LLM Chain (Gemini -> Groq -> OpenRouter)"]
    Market["Market Data and Broker (Upstox API)"]

    Operator -->|"HTTPS UI"| Web
    Operator -->|"Bot Commands and 2FA"| TG
    Web -->|"REST API + SSE (API_BASE)"| Bot
    Cron -->|"1-Min Trigger (08:55-16:00 IST)"| Bot
    TG -->|"POST /api/v1/telegram/webhook"| Bot
    Bot -->|"SQLAlchemy 2.0 + psycopg3"| DB
    Bot -->|"HTTPS (httpx)"| TG
    Bot -->|"Gateway + Circuit Breaker"| LLM
    Bot -->|"OHLCV / Orders (Future Live)"| Market
```

### Key Codebases in This Repository

| Directory | Responsibility | Primary Stack | Entrypoint / Key Index |
| :--- | :--- | :--- | :--- |
| `contract/` | Source-of-truth HTTP & SSE interface shared by backend and frontend | OpenAPI 3.1 YAML | [openapi.yaml](file:///Users/utkristved/Desktop/Project-Vantage/contract/openapi.yaml), [CHANGELOG.md](file:///Users/utkristved/Desktop/Project-Vantage/contract/CHANGELOG.md) |
| `bot/` | FastAPI control plane, database models, paper engine, Telegram bot, LLM gateway | Python 3.12, FastAPI, SQLAlchemy 2.0, Alembic | [main.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/main.py), [pyproject.toml](file:///Users/utkristved/Desktop/Project-Vantage/bot/pyproject.toml) |
| `web/` | Single-page trading terminal UI with live/mock fallback | React 19, TypeScript 6, Vite 8, TanStack Query v5 | [package.json](file:///Users/utkristved/Desktop/Project-Vantage/web/package.json), [App.tsx](file:///Users/utkristved/Desktop/Project-Vantage/web/src/App.tsx) |
| `docs/` | Architecture decisions, work breakdown, hosting spikes, live status | Markdown | [STATUS.md](file:///Users/utkristved/Desktop/Project-Vantage/docs/STATUS.md), [README.md](file:///Users/utkristved/Desktop/Project-Vantage/docs/README.md) |

---

## 2. Infrastructure & Hosting Decisions (Railway, Neon, No Redis)

### Why Serverless Wake-Per-Tick Dictates Everything

Traditional trading bots run as stateful, always-on daemons (`while True: sleep(60)`), holding positions and open orders in RAM. On free/low-cost cloud tiers, an always-on process either exhausts monthly compute hours or leaks budget on 17+ idle hours every day when NSE is closed.

Instead, Project Vantage treats the backend as **stateless between 1-minute ticks**:

```mermaid
sequenceDiagram
    participant Cron as "Cloudflare Worker (IST 09:15-15:30)"
    participant Rail as "Railway Serverless Container"
    participant Store as "PostgresAccountStore (Neon DB)"
    participant Core as "PaperAccount (Pure Python)"

    Cron->>Rail: Wake / Tick Request
    Note over Rail: Cold start ~1.5s if idle > 6-10 min
    Rail->>Store: load(profile_id)
    Store-->>Rail: Opaque JSONB snapshot
    Rail->>Core: PaperAccount.from_snapshot(snapshot)
    Rail->>Core: Evaluate strategy + account.on_bar(bar)
    Core-->>Rail: Updated state + ProfileTickResult events
    Rail->>Store: save(profile_id, state, result) in 1 transaction
    Store-->>Rail: Commit OK
    Rail-->>Cron: HTTP 200 (rss_mb, cold_start logged)
    Note over Rail: Sleeps after 6-10 min idle -> Zero idle cost
```

### Fundamentals: Cold Starts, Connection Pooling, and Memory Budget

- **Cold Start:** When a serverless container scales to zero, incoming traffic must boot the Linux container, start Python, import modules, initialize SQLAlchemy, and open a database socket before serving the request.
- **Neon Scale-to-Zero:** Serverless Postgres also suspends compute after ~5 minutes of inactivity. A TCP socket left open in a connection pool becomes half-open ("stale") when Neon wakes up.
- **Solution in [db.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/db.py#L12-L19):**
  - `pool_pre_ping=True`: SQLAlchemy runs a lightweight `SELECT 1` before handing out a pooled connection and transparently replaces dead sockets.
  - `pool_recycle=240`: Recycles Postgres connections every 4 minutes (before Neon's 5-minute idle suspension), alongside tight `pool_size=3, max_overflow=2`.

### Why We Chose Each Provider Over Alternatives

| Component | Chosen Option | Alternatives Evaluated & Rejected | Evidence & Engineering Rationale |
| :--- | :--- | :--- | :--- |
| **Bot Compute** | **Railway Serverless (Singapore)** | **Render Free** | Render Free failed Check 1 hosting spikes (76% / 0% container start reliability). Railway Singapore achieved **60/61 cold wakes** (~1.5s median), `~$0.0038/day` (`~$0.08/mo`) for the probe service, and stays within the `\$1/mo` credit if bot RSS stays `<= 250 MB` and off-hours dashboard polling is avoided ([STATUS.md](file:///Users/utkristved/Desktop/Project-Vantage/docs/STATUS.md)). |
| **Database** | **Neon PostgreSQL** | SQLite file on container disk; managed RDS | Serverless container filesystems are ephemeral across deploys/sleeps. Neon gives full ACID PostgreSQL with free tier scale-to-zero and JSONB support. |
| **Cache / Queue / State** | **PostgreSQL (`llm_cache`, `paper_account_state`)** | **Upstash Redis** | A 1-minute tick loop + health checks + LLM caching would burn through Upstash Redis's free command cap quickly. Using tables in Postgres eliminates a whole network hop, vendor account, and failure mode. |
| **Market Clock** | **Explicit IST Clock Helper** | System local time (`datetime.now()`) | Cloud servers run in UTC. [market_clock.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/market_clock.py) anchors every boundary explicitly to `Asia/Kolkata` (`PRE_OPEN=09:00`, `OPEN=09:15`, `CLOSING=15:15`, `CLOSE=15:30`, `TICK_WINDOW=08:55-16:00`). |

> [!IMPORTANT]
> Because Railway wakes on *any* HTTP request and charges memory + CPU per active minute, the React dashboard must never blindly poll the Railway backend when the NSE market is closed.

---

## 3. Contract-First API Design (`OpenAPI 3.1`, FastAPI, Pydantic v2)

### How It Works

Before writing frontend views or backend handlers, both teams align on [openapi.yaml](file:///Users/utkristved/Desktop/Project-Vantage/contract/openapi.yaml) and bump [CHANGELOG.md](file:///Users/utkristved/Desktop/Project-Vantage/contract/CHANGELOG.md). The Python API implements those endpoints in [api.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/api.py) using request/response schemas in [schemas.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/schemas.py), while the React client mirrors the exact payload shapes in [client.ts](file:///Users/utkristved/Desktop/Project-Vantage/web/src/api/client.ts).

Notice in [main.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/main.py#L16-L31):
- Interactive Swagger docs (`docs_url="/api/docs"`) are disabled automatically when `BOT_ENV=prod` so attackers cannot enumerate internal operational routes.
- CORS is locked down to explicit `settings.origins` (`GET`, `PUT`, `POST`, `Authorization`, `Content-Type`).

### Fundamentals to Learn

1. **Type-Hinted Validation (Pydantic v2):** Traditional Python accepts any dictionary at runtime until a `KeyError` crashes deep inside business logic. Pydantic validates JSON payloads *at the edge* using Python type hints, backed by a Rust core (`pydantic-core`), turning malformed inputs into structured `HTTP 422` errors automatically.
2. **Dependency Injection (`Depends(...)`):** In FastAPI, route functions declare *what they need*—such as `session: Session = Depends(get_session)` or `_: str = Depends(require_admin)`. FastAPI executes those dependencies before the handler, injects their return value, and guarantees `finally:` cleanup runs after the response (closing the DB session cleanly).
3. **12-Factor Environment Configuration:** [settings.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/settings.py) uses `pydantic-settings` to load `.env` variables once via `@lru_cache`. Even Postgres URL quirks (`postgres://` or `postgresql://` vs `postgresql+psycopg://` required by SQLAlchemy + `psycopg` v3) are normalized cleanly in a `@field_validator`.

### Why FastAPI + Pydantic v2 Over Alternatives

- **Versus Flask:** Flask requires manual marshmallow/wtforms boilerplate, has no built-in OpenAPI schema generation, and lacks native async/type-checked dependency injection.
- **Versus Django / DRF:** Django bundles an opinionated admin, template engine, and heavier memory footprint—working directly against our `<= 250 MB` Railway RAM budget. FastAPI gives typed API contracts with minimal memory overhead.

---

## 4. Database Architecture, Migrations & Financial Precision

### How It Works

All persistence models live in [models.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/models.py), mapped using SQLAlchemy 2.0 typed `Mapped[...]` declarations and versioned sequentially via Alembic migrations:

1. `0001_schema_v1.py` — Core ticks, 1m/5m candles, orders, positions, trades, config registry, config change requests, audit log, system state, tick runs.
2. `0002_add_profiles_and_horizon.py` — Multi-profile support (`default`, `live_pilot`), `horizon` (`INTRADAY` / `SWING`), expanded exit reasons (`TIME_STOP`, `MAX_HOLD`).
3. `0003_add_llm_tables.py` — `llm_calls` audit log and `llm_cache` table.
4. `0004_add_paper_account_state_and_tick_metrics.py` — `paper_account_state` JSONB snapshot table + `rss_mb` and `cold_start` observability columns on `tick_runs`.

### Core Database Tables

```mermaid
erDiagram
    PROFILES ||--o{ ORDERS : "owns"
    PROFILES ||--o{ POSITIONS : "owns"
    PROFILES ||--o{ TRADES : "owns"
    PROFILES ||--|| PAPER_ACCOUNT_STATE : "snapshot"
    ORDERS ||--o| POSITIONS : "position_id (nullable)"
    POSITIONS ||--o{ TRADES : "closes_into"
    CONFIG_REGISTRY ||--o{ CONFIG_CHANGE_REQUESTS : "2fa_pending"

    PROFILES {
        string id PK
        string name
        bigint starting_capital_paise
    }
    PAPER_ACCOUNT_STATE {
        string profile_id PK
        jsonb snapshot
        datetime updated_at
    }
    ORDERS {
        string id PK
        string profile_id FK
        string horizon
        string side
        numeric price
        string status
    }
    POSITIONS {
        string id PK
        string profile_id FK
        int qty
        numeric entry_price
        bigint entry_fees_paise
    }
    TRADES {
        string id PK
        string profile_id FK
        bigint realized_pnl_paise
        bigint fees_paise
        string exit_reason
    }
```

### Fundamentals: SQLAlchemy 2.0, Dialect Parity, and Financial Math

1. **Financial Arithmetic Without Float Bugs:**
   In binary floating point (`float`), `0.1 + 0.2 == 0.30000000000000004`. Accumulating tiny rounding errors across hundreds of trades corrupts capital reconciliation.
   - **Rule 1 (Paise Integers):** Cash, capital, margin, fees, and PnL are stored as exact **64-bit integer paise** (`PAISE_PER_RUPEE = 100`, so ₹1,00,000 = `10_000_000` paise). Zero rounding drift, exact equality checks.
   - **Rule 2 (Fixed-Point Decimal Prices):** Share prices, stop triggers, and targets use `Decimal` (`Numeric(12, 2)` in SQL) aligned to NSE's `TICK_SIZE = Decimal("0.05")`.
   - **Rule 3 (Net-of-Fees PnL Convention):** As finalized in WP-22b, `trades.realized_pnl_paise` stores **net realized PnL** after both entry and exit fees (`gross_pnl = realized_pnl_paise + fees_paise`).

2. **SQLite-to-PostgreSQL Parity:**
   Running a local Postgres container for every quick unit test slows feedback loops. Instead, [models.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/models.py#L38-L41) defines cross-dialect types:
   - `JsonType = JSON().with_variant(JSONB(), "postgresql")` — uses fast binary `JSONB` in Neon Postgres, standard `JSON` in SQLite.
   - `BigId = BigInteger().with_variant(Integer(), "sqlite")` — uses `BIGINT` in Postgres, while preserving SQLite `INTEGER PRIMARY KEY` auto-increment semantics.
   - Migrations wrap `ALTER TABLE` steps in `batch_alter_table` so all 4 migrations replay cleanly on SQLite too.

> [!WARNING]
> PostgreSQL stores timestamps with timezone, whereas SQLite strips `tzinfo` upon readback. Always pass datetimes through a helper (like `_aware()` in [api.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/api.py#L54-L57) or `models.utcnow`) before subtracting `datetime` objects across test and prod environments.

---

## 5. The Paper Trading Engine & Persistence Boundary (Clean Architecture)

### Architectural Pattern: Functional Core, Imperative Shell

Originally, there was a risk of coupling trading simulation logic directly to SQLAlchemy tables. Instead, WP-22/22b enforces a clean **Ports & Adapters** boundary:

```
+-------------------------------------------------------------------+
|               IMPERATIVE SHELL (DB & HTTP Boundary)               |
|  bot/app/api.py   +   bot/app/paper_store.py (PostgresAccountStore) |
|  Reads/writes Neon Postgres tables in one ACID transaction        |
+---------------------------------+---------------------------------+
                                  |  Calls pure domain objects &
                                  |  serializes opaque JSON snapshot
                                  v
+-------------------------------------------------------------------+
|               FUNCTIONAL CORE (Zero DB / HTTP Imports)            |
|  bot/app/paper/: account.py, accounting.py, fills.py,             |
|                  slippage.py, fees.py, common.py                  |
|  Pure Python dataclasses + Decimal + int -> Deterministic math     |
+-------------------------------------------------------------------+
```

**Why this matters:**
- You can instantiate `PaperAccount` in a millisecond inside a unit test or a 5-year historical backtester (`WP-80`) with **zero database mocks**.
- No accidental `session.commit()` or HTTP timeout can ever corrupt an accounting calculation mid-tick.

### How the Paper Core Works Inside `bot/app/paper/`

1. **Adverse Slippage ([slippage.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/slippage.py)):**
   Market and triggered stop orders fill worse than their reference price by `SlippageModel(bps=Decimal("5"))` (0.05%), snapped outward onto NSE's ₹0.05 tick grid (`ceil_to_tick` for `BUY`, `floor_to_tick` for `SELL`). Slippage can *never* help a trade.
2. **Pessimistic Intrabar Fill Rules ([fills.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/fills.py)):**
   - **No Lookahead Bias:** Signals generated on bar $N$ execute on bar $N+1$ at earliest.
   - **Market Orders:** Fill at `bar.open` with adverse slippage.
   - **Limit Orders:** By default (`limit_requires_trade_through=True`), touching the limit price isn't enough (your resting order might sit at the back of the exchange queue); the bar must trade at least 1 tick (`₹0.05`) through it—or gap open past it (giving realistic price improvement with zero slippage).
   - **Stop / Bracket Priority:** Within a single 1-minute bar, we cannot tell whether the high or low happened first. To prevent optimistic backtests, if **both** stop and target are touched inside the same bar, `fills.py` assumes the **stop loss hit first**, unless the bar gapped open past the target and never touched the stop.
3. **Exact Upstox NSE Cash Fee Model ([fees.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/fees.py)):**
   Models every real statutory charge in paise (`round_half_up`):
   - Brokerage (Intraday: `min(₹20, 0.1% of turnover)`; Delivery/Swing: flat `₹20` per order)
   - STT (`0.025%` sell-side intraday; `0.1%` both sides delivery)
   - Exchange transaction (`0.00307%`), IPFT (`0.0001%`), SEBI turnover (`0.0001%`)
   - Stamp duty (`0.003%` buy-side intraday; `0.015%` buy-side delivery)
   - DP Charge (`₹20` once per scrip per day on delivery sells, tracked by account state)
   - GST (`18%` applied once on the sum of rounded taxable charges: brokerage + exchange + IPFT + DP)
4. **Intrabar Account Stepping ([account.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/account.py)):**
   On each bar for a symbol, `PaperAccount` processes events strictly in three phases:
   1. Pending exits at `bar.open`
   2. Queued entry orders (filling market/limit triggers)
   3. Stop/target exits on existing positions (waiting 1 bar before checking stops/targets on a limit order that just filled on this same bar)
5. **Single-Transaction Postgres Adapter ([paper_store.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper_store.py)):**
   `PostgresAccountStore.load(profile_id)` reads the `paper_account_state.snapshot` JSONB row. After the tick runs, `save(profile_id, state, result)` executes inside a single `with self._session_factory() as session, session.begin():` transaction—updating the JSONB snapshot while simultaneously writing human-readable rows into `orders`, `positions`, and `trades` (prefixing integer core IDs with `f"{profile_id}:{raw_id}"` so multiple profiles like `default` and `live_pilot` never collide, and detaching `orders.position_id = None` on full position close so the closed `Position` row can transition cleanly to `trades`).

---

## 6. Runtime Control Plane, Config Registry & 2FA Security

### How Config-as-Data & Optimistic Concurrency Work

Rather than hardcoding risk numbers in code or requiring a redeploy to adjust a stop-loss cap, tunable parameters live in Postgres table `config_registry` (seeded via [config_seed.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/config_seed.py)). Each row carries its own validation metadata: `type` (`number`, `boolean`, `select`, `string`), `min`, `max`, `step`, `options`, `level` (`normal` vs `sensitive`), and `version`.

```mermaid
sequenceDiagram
    participant UI as "Web Dashboard (Bearer Auth)"
    participant API as "FastAPI (/api/v1/config/{key})"
    participant Cfg as "config_service.py"
    participant DB as "Postgres (config_registry + audit_log)"
    participant TG as "Operator Telegram"

    UI->>API: PUT value + expected_version
    API->>Cfg: request_update(..., expected_version)
    Cfg->>Cfg: validate_value(min/max/step/options)
    alt expected_version != DB entry.version
        Cfg-->>API: VersionConflict -> HTTP 409
    else level == "normal"
        Cfg->>DB: Update value, version += 1, write audit_log
        Cfg-->>UI: HTTP 200 APPLIED
    else level == "sensitive"
        Cfg->>DB: Insert ConfigChangeRequest (PENDING, 10m TTL)
        API->>TG: Send inline Approve / Reject buttons
        Cfg-->>UI: HTTP 202 PENDING_CONFIRMATION
        TG->>API: POST /telegram/webhook (/confirm req_id)
        API->>DB: Verify allowlist + apply + audit_log
    end
```

### Fundamentals to Learn

1. **Optimistic Concurrency Control (OCC):**
   Suppose two operators open Settings at `version = 3`. Operator A saves a change (`version` becomes `4`). Operator B then submits an edit thinking the base is still `3`. Because [config_service.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/config_service.py) requires `expected_version` and runs an atomic conditional update, Operator B receives `HTTP 409 Conflict` (`VersionConflict`) instead of silently overwriting Operator A's change (the "Lost Update" problem). No database row locks need to be held while humans think.
2. **Two-Factor Confirmation for Sensitive Keys:**
   Changing keys like max risk per trade or enabling live mode cannot succeed via a single browser token alone. Even if the web admin password leaked, the API creates a 10-minute expiring `ConfigChangeRequest` (`HTTP 202`) and forces an out-of-band confirmation from the operator's allowlisted Telegram account (`/confirm <id>` or inline button).
3. **Password Hashing (`scrypt`) & Constant-Time Comparison ([security.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/security.py)):**
   - **Why `scrypt` over `SHA256`?** Plain SHA256 is too fast—GPUs can brute-force billions of hashes per second. Python stdlib `hashlib.scrypt` (`n=2**14, r=8, p=1, dklen=32`) with a random 16-byte salt is **memory-hard**, making GPU/ASIC brute force prohibitively expensive without adding third-party dependencies.
   - **Why `hmac.compare_digest`?** Standard string `==` short-circuits on the first mismatched byte, leaking timing side-channel clues. Constant-time comparison checks every byte uniformly.

---

## 7. Telegram Bot Architecture & Production Hardening

### Webhooks vs Long Polling

A naive Python bot uses long polling (`getUpdates` in an infinite `while True` loop). On **Railway Serverless**, a continuous polling loop prevents the container from ever idling to sleep—burning the entire monthly budget immediately—or dies every time the container suspends.

Instead, Project Vantage registers a **Webhook** ([telegram_setup.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/telegram_setup.py)): Telegram's servers send an HTTPS `POST /api/v1/telegram/webhook` directly to Railway *only* when the operator sends a command or taps a button.

### Four Critical Security Hardening Rules in [api.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/api.py#L208-L232), [telegram_service.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/telegram_service.py#L58-L75), and [main.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/main.py#L11-L13)

1. **Webhook Secret Verification (Fail-Closed in Prod):**
   Anyone on the internet can discover a public URL and send fake JSON claiming `"from": {"id": <your_id>}`. Telegram passes `X-Telegram-Bot-Api-Secret-Token` on real deliveries, validated with `hmac.compare_digest`. If `TELEGRAM_WEBHOOK_SECRET` is missing while `BOT_ENV=prod`, the route rejects updates with `HTTP 503` instead of skipping validation.
2. **Allowlist Verification (Fail-Closed in Prod):**
   `verify_user_authorization` checks `settings.allowed_telegram_users` (`TELEGRAM_CHAT_ID` + `TELEGRAM_ALLOWED_USER_IDS`). In `prod`, an empty allowlist denies *everyone* rather than failing open.
3. **Token Redaction in Logs:**
   Telegram Bot API URLs embed the secret token directly in the path (`https://api.telegram.org/bot<TOKEN>/sendMessage`). Because `httpx` logs full request URLs at `INFO`, [main.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/main.py#L12-L13) forces `httpx` and `httpcore` loggers to `WARNING` so tokens never hit Railway log aggregators.
4. **Safe Local Dry-Run Mode:**
   In [telegram_client.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/telegram_client.py#L30-L32), when `TELEGRAM_BOT_TOKEN` is unset (tests / local dev), outgoing alerts safely log `[Telegram Dry-Run]` instead of failing or hitting live APIs.

### Command Surface

Built in [telegram_service.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/telegram_service.py):
- **Control Plane:** `/status`, `/kill [reason]`, `/resume`, `/pending`, `/confirm <id>`, `/reject <id>`
- **Observability & Digest (WP-31):** `/positions [profile]`, `/orders [profile]`, `/pnl [profile]`, `/risk`, `/digest`, plus formatted HTML push alerts on entries (`send_trade_alert`), exits (`send_exit_alert`), and EOD summaries (`send_daily_digest`).

---

## 8. Frontend Workstation Architecture (`React 19`, `TypeScript 6`, `TanStack Query`, `Lightweight Charts`)

### Stack & Versions ([package.json](file:///Users/utkristved/Desktop/Project-Vantage/web/package.json))

- **UI Framework:** `react` `^19.3.1` + `typescript` `~6.0.3` bundled with `vite` `^8.3.6`
- **Server-State Sync:** `@tanstack/react-query` `^5.106.1`
- **Financial Charting:** `lightweight-charts` `^5.2.1` (TradingView's HTML5 Canvas library)

### How It Works

[App.tsx](file:///Users/utkristved/Desktop/Project-Vantage/web/src/App.tsx) implements an institutional trading terminal shell (`VantageShell`) with 10 views (`Overview`, `Positions`, `Risk`, `Journal`, `News`, `Charts`, `Strategies`, `Earnings`, `Backtest`, `Gateway`), a collapsible watchlist pane, keyboard shortcuts (`useTerminalShortcuts`), and a dockable bottom order/trade ledger (`DockableLedger`).

Two deliberate architectural patterns make `/web` resilient:

1. **Contract-Synchronized Mock Mode ([client.ts](file:///Users/utkristved/Desktop/Project-Vantage/web/src/api/client.ts), [stream.ts](file:///Users/utkristved/Desktop/Project-Vantage/web/src/api/stream.ts)):**
   When `VITE_API_BASE` points to `localhost` or `'mock'`, the UI serves rich realistic NSE fixtures persisted in browser `localStorage` and simulates live 4-second tick pulses in `useVantageStream()`. This decoupled frontend development (`WP-04`..`WP-09`) completely from waiting on live backend trading ticks—without sacrificing type parity.
2. **TanStack Query vs `useEffect` Fetching:**
   Managing polling intervals, stale caches, background refetching, deduplication across sibling components, and error retries inside manual `useEffect` hooks quickly turns messy. TanStack Query treats remote JSON as *synchronized server state* keyed by `['portfolio']`, `['positions']`, `['configList']`, etc., invalidating cleanly after mutations.

### Why TradingView `lightweight-charts` Over SVG Chart Libraries

Standard React chart libraries (`recharts`, `chart.js` wrappers) often mount hundreds of DOM/SVG `<rect>` and `<path>` nodes per candlestick series, causing lag during pan/zoom. `lightweight-charts` draws directly onto an HTML5 `<canvas>` at 60 FPS in ~45 KB gzipped, built specifically for OHLC candlesticks and volume histograms.

---

## 9. AI / LLM Gateway Architecture (`WP-40`: Quota, Failover, Circuit Breaker, Cache)

### Cardinal Rule: Advisory Only

In Project Vantage, LLMs **never place trades**. Market execution relies strictly on deterministic indicators, price action, and risk budgets. LLMs sit behind [gateway.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/llm/gateway.py) solely for structured intelligence tasks (news sentiment classification, earnings extraction) with a hard cap of `< 60` free-tier API calls per IST day (`llm.daily_call_cap` capped by `settings.llm_calls_limit = 60`).

### Request Lifecycle Inside `LLMGateway`

```mermaid
flowchart TD
    Req["Structured Prompt Request + Pydantic Model T"] --> Hash["SHA256(schema + system + prompt)"]
    Hash --> Cache{"In llm_cache and not expired?"}
    Cache -->|"Yes"| Hit["Log CACHE_HIT (0 quota used) -> Parse and Return"]
    Cache -->|"No"| Quota{"get_calls_today < daily_cap?"}
    Quota -->|"No"| ErrQ["Raise QuotaExceededError"]
    Quota -->|"Yes"| Loop["Loop llm.provider_priority (gemini -> groq -> openrouter)"]
    Loop --> CB{"Circuit Breaker Available?"}
    CB -->|"Open (cooldown 180s)"| Next["Skip to Next Provider"]
    CB -->|"Closed"| Call["Invoke Provider API"]
    Call -->|"Failure"| Fail["circuit_breaker.record_failure() -> Next"]
    Call -->|"Success"| Repair["repair_json_content() + Pydantic validate()"]
    Repair --> Save["circuit_breaker.record_success() + Save llm_cache (24h) + Log LLMCall"]
```

### Fundamentals to Learn

1. **Content-Addressable SHA256 Cache ([cache.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/llm/cache.py)):**
   Hashing `schema_name :: system_prompt :: prompt` creates a deterministic key in Postgres (`llm_cache`, 24-hour TTL). Identical news headlines evaluated across ticks hit Postgres (`status = CACHE_HIT`) and consume **zero** external API quota.
2. **Circuit Breaker Pattern ([quota.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/llm/quota.py)):**
   If Gemini starts timing out or returning 503s, retrying it on every tick wastes latency (critical on serverless!) and causes cascading delays. `ProviderCircuitBreaker` tracks consecutive failures per provider; at `CONSECUTIVE_FAILURE_THRESHOLD = 2`, it trips **OPEN** for `CIRCUIT_COOLDOWN_SECONDS = 180`, immediately routing callers to `groq` or `openrouter`.
3. **Structured Output Defense (`repair_json_content`):**
   LLMs frequently wrap valid JSON inside Markdown fences (` ```json ... ``` `), prepend prose ("Here is your JSON:"), or leave trailing commas (`{"a": 1,}`). `repair_json_content()` strips fences, slices from first `{` to last `}`, removes trailing commas, and validates strictly against a caller-supplied Pydantic `BaseModel`. Unparseable junk raises `LLMParseError` cleanly rather than poisoning downstream tables.

---

## 10. Developer Workflow, Testing Strategy & Study Roadmap

### How Verification Works in This Repo

- **Backend Tests (`uv run pytest`):** Runs the full backend suite across config validation, Telegram webhook/allowlist security, WP-31 alerts/commands, LLM gateway caching/failover/circuit breakers, `PaperAccount` accounting/fees/fills/slippage, and `PostgresAccountStore` transactions—using in-memory SQLite (`StaticPool`) and deterministic mocks.
- **Backend Linter (`uv run ruff check .`):** Enforces style, unused imports, bugbear patterns, and `100`-char line length via [pyproject.toml](file:///Users/utkristved/Desktop/Project-Vantage/bot/pyproject.toml).
- **Frontend Checks (`npm run build && npm run lint`):** Runs `tsc -b` strict TypeScript checking, Vite production bundling, and ESLint (`web/package.json`).

### Self-Study Roadmap: Mastering Project Vantage Layer by Layer

If you want to learn the whole codebase from fundamentals upward, follow this order:

1. **Domain Math & Accounting (Zero infrastructure distractions):**
   Read [common.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/common.py) -> [slippage.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/slippage.py) -> [fees.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/fees.py) -> [fills.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/fills.py) -> [account.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper/account.py). Notice how everything is pure functions and frozen dataclasses.
2. **Persistence & Transactions:**
   Read [models.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/models.py) and [paper_store.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/paper_store.py) to see how pure state objects map atomically into relational tables.
3. **Web APIs, DI & Auth:**
   Trace a request through [main.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/main.py) -> [api.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/api.py) -> [security.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/security.py) -> [config_service.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/config_service.py).
4. **External Integrations (Telegram & LLMs):**
   Compare [telegram_service.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/telegram_service.py) (webhook dispatch + fail-closed checks) with [gateway.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/llm/gateway.py) + [quota.py](file:///Users/utkristved/Desktop/Project-Vantage/bot/app/llm/quota.py) (circuit breaker + caching).
5. **UI State & Charts:**
   Trace `VantageShell` in [App.tsx](file:///Users/utkristved/Desktop/Project-Vantage/web/src/App.tsx) alongside [client.ts](file:///Users/utkristved/Desktop/Project-Vantage/web/src/api/client.ts) and [stream.ts](file:///Users/utkristved/Desktop/Project-Vantage/web/src/api/stream.ts) to see how React Query and mock-fallback keep the terminal snappy.
