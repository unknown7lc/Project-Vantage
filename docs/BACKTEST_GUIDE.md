# Project Vantage — Backtest & Walk-Forward Guide (WP-80 / WP-82 / WP-84)

> **Engine Path:** `bot/app/backtest/` (`run_tick` + `VantageStrategyV1` + `RiskEngine` + `PaperAccount`)  
> **CLI Runner:** `scripts/run_backtest.py`  
> **Dated NSE Fees:** `0.00297%` exchange transaction charge before `2026-03-01`, `0.00307%` from `2026-03-01` onward  
> **Zero Train/Serve Skew:** Emits the exact `TRADE_COLUMNS` (50), `ORDER_COLUMNS` (20), and `DECISION_COLUMNS` (13) schema used by `scripts/export_trade_dataset.py`

---

## 1. Option 1 — Quick Replay on Neon Postgres (`candles_5m`)

Use this to backtest recent trading sessions already stored in Neon without downloading the 2-year Parquet archive first. Run from the repo root.

### macOS / Linux
```bash
export DATABASE_URL="postgresql+psycopg://<your-neon-connection-string>"

PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_backtest \
  --name "Recent Neon Replay" \
  --strategy all \
  --from 2026-11-16 \
  --to 2026-11-30 \
  --source db \
  --analyze \
  --format both
```

### Windows (`cmd.exe`)
```cmd
set "DATABASE_URL=postgresql+psycopg://<your-neon-connection-string>"
set PYTHONPATH=bot;.

bot\.venv\Scripts\python.exe -m scripts.run_backtest --name "Recent Neon Replay" --strategy all --from 2026-11-16 --to 2026-11-30 --source db --analyze --format both
```

*(You can also pass `--database-url "..."` directly instead of setting `DATABASE_URL`.)*

---

## 2. Option 2 — Full 2-Year NIFTY 50 Archive + Walk-Forward & ML Analysis

### Step 1: Download the local WP-24 Parquet archive (`data/archive/`, gitignored)
`5m` bars download and replay much faster than `1m` (and `load_bars_from_parquet` automatically expands `5m` bars deterministically into `1m` bars when `1m` files are absent).

**macOS / Linux:**
```bash
export UPSTOX_ANALYTICS_TOKEN="<your-upstox-analytics-token>"

# Optional 2-symbol smoke test:
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.archive_historical \
  --symbols RELIANCE,TCS --intervals 5m --years 2

# Full 50-ticker NIFTY 50 archive:
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.archive_historical \
  --intervals 5m --years 2
```

**Windows (`cmd.exe`):**
```cmd
set "UPSTOX_ANALYTICS_TOKEN=<your-upstox-analytics-token>"
set PYTHONPATH=bot;.

bot\.venv\Scripts\python.exe -m scripts.archive_historical --intervals 5m --years 2
```

### Step 2: Run the 2-year backtest, parameter sensitivity, and purged walk-forward validation
Add `--save-db` (with `DATABASE_URL` exported and Alembic `0011` applied) to store the run in Postgres `backtest_runs` so it renders in the **Backtest Lab** UI.

**macOS / Linux:**
```bash
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_backtest \
  --name "2Y NIFTY50 Candidate" \
  --strategy trend_breakout \
  --from 2024-11-01 \
  --to 2026-11-01 \
  --capital 100000 \
  --slippage-bps 5 \
  --archive-dir data/archive \
  --sensitivity-param strategy.trend_breakout.volume_multiplier \
  --sensitivity-values 1.4,1.8,2.2 \
  --walk-forward-folds 4 \
  --embargo-days 5 \
  --analyze \
  --out-dir data/backtest_exports/2y_candidate \
  --save-db
```

**Windows (`cmd.exe`):**
```cmd
set PYTHONPATH=bot;.
bot\.venv\Scripts\python.exe -m scripts.run_backtest --name "2Y NIFTY50 Candidate" --strategy trend_breakout --from 2024-11-01 --to 2026-11-01 --capital 100000 --slippage-bps 5 --archive-dir data/archive --sensitivity-param strategy.trend_breakout.volume_multiplier --sensitivity-values 1.4,1.8,2.2 --walk-forward-folds 4 --embargo-days 5 --analyze --out-dir data/backtest_exports/2y_candidate --save-db
```

---

## 3. Option 3 — Backtest Lab Web UI & HTTP API

- **Endpoints:**
  - `GET /api/v1/backtest/runs` — List saved backtest summaries.
  - `GET /api/v1/backtest/runs/{id}` — Retrieve full `BacktestDetail` (equity curve, drawdown, monthly heatmap, 1,000-iteration Monte Carlo bands, parameter sensitivity, and trade log).
  - `POST /api/v1/backtest/runs` (`adminBearer` required) — Trigger a synchronous simulation run (**capped at `<= 60` calendar days** to respect Railway Serverless `<= 250 MB` RSS and HTTP timeouts; multi-month/2-year runs use `scripts/run_backtest.py --save-db`).
- **In the UI:** Open the **Backtest Lab** tab, unlock **Operator Controls**, and click **`+ RUN SIMULATION`**.

---

## 4. Exported Output Bundle (`data/backtest_exports/latest/` by default)

| File | Contents |
|------|----------|
| `trades_features.csv` / `.parquet` | 50-column ML dataset (`TRADE_COLUMNS`): exact paise PnL/fees, `r_multiple`, IST `entry_hour_bucket`, `sector`, `mfe_paise`/`mae_paise`, and zero-lookahead entry `IndicatorCalculator` values |
| `orders_ledger.csv` / `.parquet` | 20-column order lifecycle (`ORDER_COLUMNS`): `PENDING`, `FILLED`, `CANCELLED`, `REJECTED`, slippage bps, fees |
| `decisions_journal.csv` / `.parquet` | 13-column decision log (`DECISION_COLUMNS`): executed entries + counterfactual `SKIP_ENTRY` / `BLOCKED` signals |
| `summary.json` | Aggregate KPIs plus `by_strategy`, `by_exit_reason`, `by_hour_bucket`, `by_sector` |
| `backtest_detail.json` | Full OpenAPI `BacktestDetail` payload |
| `feature_analysis.json` | MAE/MFE stop/target capture diagnostics, RSI/volume/VWAP/ATR buckets, blocked-signal counts, and purged L2 logistic meta-model (`status: "ready"` when `>= 40` warmed-up trades) |
| `walk_forward.json` | Per-fold chronological out-of-sample metrics and embargo gaps (written when `--walk-forward-folds > 0`) |

---

## 5. CLI Flags Reference (`scripts/run_backtest.py`)

- `--name`: Run label stored in summary & DB.
- `--strategy`: `all` | `trend_breakout` | `mean_reversion` | `earnings_drift` (default: `all`).
- `--from` / `--to`: Inclusive IST date bounds (`YYYY-MM-DD`, required).
- `--capital`: Initial capital in INR (default: `100000`).
- `--slippage-bps`: Simulated market-order slippage in basis points (default: `5.0`).
- `--symbols`: Comma-separated ticker subset (e.g. `RELIANCE,TCS,HDFCBANK`); omit for all available symbols.
- `--source`: `parquet` (default) | `db`.
- `--archive-dir`: Parquet root directory (default: `data/archive`).
- `--database-url`: Optional SQLAlchemy connection string overriding `DATABASE_URL`.
- `--no-news-filter` / `--no-earnings-filter`: Ablation flags disabling news or earnings blackout/drift filters.
- `--config-override KEY=VAL`: Repeatable override for any `CONFIG_SEED` key (e.g. `--config-override strategy.trend_breakout.lookback_bars=25`).
- `--sensitivity-param` & `--sensitivity-values`: Comma-separated parameter sweep (e.g. `1.4,1.8,2.2`).
- `--walk-forward-folds` & `--embargo-days`: Chronological purged walk-forward validation (embargo defaults to `5` days).
- `--format`: `csv` | `parquet` | `both` (default: `both`).
- `--out-dir`: Export directory (default: `data/backtest_exports/latest`).
- `--analyze`: Print `feature_analysis.json` diagnostics to stdout.
- `--save-db`: Persist run summary and `BacktestDetail` to Postgres `backtest_runs`.
- `--adjust-corporate-actions`: Apply WP-81 corporate-action adjustments to Parquet bars before `ex_date` (e.g. `TMPV` pre-`2025-10-14` demerger).
- `--auto-infer-demerger`: Automatically infer the demerger multiplier from the `ex_date` overnight gap when adjusting bars.
- `--enforce-survivorship`: Restrict daily new entries to point-in-time NIFTY 50 constituents (`nifty50_members_on(d)`).
- `--load-db-context`: Load zero-lookahead News & Earnings context (`NewsScore`, `EarningsEvent`, `EarningsReport`) from Postgres.

---

## 6. WP-81 Archive Readiness Audit & WP-70 Weekly Burn-In Review

Before running a multi-year backtest, audit your Parquet archive for missing symbols, missing NSE trading days (using the 2022–2026 `HISTORICAL_NSE_HOLIDAYS` calendar), and unadjusted overnight price cliffs:

```bash
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.prep_backtest_data \
  --from 2024-11-01 --to 2026-11-01 \
  --archive-dir data/archive \
  --show-members-on 2024-06-03 \
  --no-fail
```

To generate a weekly burn-in health & execution review report (WP-70) from Neon Postgres:

```bash
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.burnin_review --days 7 --out-md docs/reports/burnin_latest.md
```

---

## 7. WP-82 Suite Runner & WP-84 Go/No-Go Parity Review

Run the full WP-82 validation matrix (all strategies, square-off vs carry-to-swing, ablations, slippage/parameter sweeps, and purged walk-forward):

```bash
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_wp82_suite \
  --from 2024-11-01 --to 2026-11-01 \
  --archive-dir data/archive \
  --adjust-corporate-actions --auto-infer-demerger \
  --out-dir data/backtest_exports/wp82_suite \
  --save-db
```

Export overlapping live paper trading sessions using [scripts/export_trade_dataset.py](../scripts/export_trade_dataset.py), then generate the formal WP-84 Go/No-Go sign-off report (`G-01`–`G-10`, see [wp84_gonogo_template.md](reports/wp84_gonogo_template.md)):

```bash
PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.gonogo_review \
  --suite-json data/backtest_exports/wp82_suite/wp82_suite.json \
  --burnin-json data/burnin_exports/burnin_14d.json \
  --paper-trades-csv data/burnin_exports/paper_dataset/trades_features.csv \
  --out-md docs/reports/wp84_gonogo_latest.md
```
