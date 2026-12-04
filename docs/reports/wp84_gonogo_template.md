# WP-84: Go/No-Go Review Guide & Sign-Off Checklist

Formal pre-Phase-9 validation workflow combining **WP-81** (archive hygiene), **WP-82** (multi-strategy backtest, ablations, friction sensitivity & purged walk-forward), **WP-70** (live paper burn-in), and **WP-84** (backtest-vs-paper parity & sign-off).

---

## 1. End-to-End Execution Pipeline

1. **Audit 2-Year Parquet Archive (WP-81):**
   ```bash
   PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.prep_backtest_data \
     --from 2024-11-01 --to 2026-11-01 \
     --archive-dir data/archive \
     --include-historical-members
   ```
2. **Run Full WP-82 Validation Suite:**
   ```bash
   PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.run_wp82_suite \
     --from 2024-11-01 --to 2026-11-01 \
     --archive-dir data/archive \
     --adjust-corporate-actions --auto-infer-demerger \
     --out-dir data/backtest_exports/wp82_suite \
     --save-db
   ```
3. **Export WP-70 Burn-In & Paper Trades:**
   ```bash
   PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.burnin_review \
     --days 14 --out-json data/burnin_exports/burnin_14d.json
   PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.export_trade_dataset \
     --format csv --out-dir data/burnin_exports/paper_dataset
   ```
4. **Generate WP-84 Go/No-Go Sign-Off Report:**
   ```bash
   PYTHONPATH=bot:. bot/.venv/bin/python -m scripts.gonogo_review \
     --suite-json data/backtest_exports/wp82_suite/wp82_suite.json \
     --burnin-json data/burnin_exports/burnin_14d.json \
     --paper-trades-csv data/burnin_exports/paper_dataset/trades_features.csv \
     --out-md docs/reports/wp84_gonogo_latest.md
   ```

---

## 2. Automated Gate Matrix (`G-01` – `G-10`)

| Gate | Category | Pass Requirement |
| --- | --- | --- |
| `G-01` | Backtest | Headline Sharpe `>= 1.50` |
| `G-02` | Backtest | Headline Max Drawdown `<= 12.0%` |
| `G-03` | Backtest | Headline Profit Factor `>= 1.30` |
| `G-04` | Backtest | Simulated Trades `>= 100` |
| `G-05` | Backtest | Net PnL after dated Upstox fees & slippage `> INR 0` |
| `G-06` | Walk-Forward | Purged chronological OOS Avg Sharpe `>= 1.00`, Worst DD `<= 15.0%`, OOS Net `> 0` |
| `G-07` | Friction | Positive Sharpe & CAGR at `>= 10.0 bps` slippage stress |
| `G-08` | Parity | `>= 5` overlapping IST days with `|ΔWinRate| <= 15%`, `|ΔAvgR| <= 0.50`, `|ΔSlip| <= 10 bps` |
| `G-09` | Burn-In | WP-70 burn-in `overall_status == PASS` (uptime `>= 99%`, RSS `<= 250 MB`, LLM cap clean) |
| `G-10` | Advisory | Layer-2 purged meta-model (`>= 40` trades; advisory only, never blocks `GO`) |

Exit codes from `scripts/gonogo_review.py`: `0` = `GO`, `2` = `CONDITIONAL_NO_GO`, `1` = `NO_GO`.
