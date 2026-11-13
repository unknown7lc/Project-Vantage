"""WP-22: paper broker core (fees, slippage, fills, accounting, per-profile account).

Pure Python: no database, FastAPI, clock or network access anywhere in this package, so the
same code runs in the live tick loop and in the backtest harness (WP-80).
"""