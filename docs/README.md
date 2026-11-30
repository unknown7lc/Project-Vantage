# Project Vantage Documentation

Welcome to the internal engineering documentation for **Project Vantage** — a clean-sheet, autonomous NSE intraday paper trading system.

## Key Documents:
- **[ARCHITECTURE_AND_TECH_STACK.md](./ARCHITECTURE_AND_TECH_STACK.md)**: In-depth guide to how every layer of Project Vantage works, the computer science & financial fundamentals behind it, and why each technology was chosen.
- **[Project_Vantage_Trade_Execution_Decision_and_LLM_Costs.pdf](./Project_Vantage_Trade_Execution_Decision_and_LLM_Costs.pdf)**: 3-page visual brief covering how every 1-minute trade executes, decision authority across Engine/Paper Core/LLM/Operator, and LLM call volume & cost controls (`$0.00/mo`).
- **[WORK_BREAKDOWN.md](./WORK_BREAKDOWN.md)**: Master work breakdown showing all completed work, remaining work packages, and clear ownership matrix (Utkrist vs Shaan vs Joint).
- **[STATUS.md](./STATUS.md)**: Live snapshot of project health, current focus, active work package states, and ADR decisions (pasted into AI sessions).
- **[BACKTEST_GUIDE.md](./BACKTEST_GUIDE.md)**: Step-by-step instructions to run WP-80 backtests (Neon DB replay, 2-year Parquet archive, sensitivity sweeps, purged walk-forward validation, ML feature export, and Backtest Lab UI).
- **[RUNBOOK.md](./RUNBOOK.md)**: Operations and disaster recovery runbook covering WP-62 failure drills.
- **[../contract/openapi.yaml](../contract/openapi.yaml)**: OpenAPI 3.1 contract specification governing the interface between `/bot` (backend) and `/web` (frontend).
- **[../contract/CHANGELOG.md](../contract/CHANGELOG.md)**: Semantic versioning changelog of the API contract.
