"""WP-21 D-035: One-time backfill script for the last 5 sessions of 5-minute bars into candles_5m.

Usage:
  set "DATABASE_URL=..." && set "UPSTOX_ANALYTICS_TOKEN=..."
  python -m scripts.backfill_candles_5m
  (from repo root or bot/ with PYTHONPATH=.)

Rules & constraints:
- Fetches from Upstox historical endpoint:
    GET /v3/historical-candle/{encoded_key}/minutes/5/{to_date}/{from_date}
- Encodes instrument key (NSE_EQ|ISIN -> NSE_EQ%7C...)
- 30-day cap per request
- Candles come newest first; we reverse to chronological order
- Non-default User-Agent: Project-Vantage/1.0
- Today's date returns nothing from historical endpoint, so the window ends on the most
  recent completed trading day before today
- Idempotent: upserts via app.candles_store.upsert_candles_5m
"""

import argparse
import json
import logging
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import date, datetime
from decimal import Decimal
from typing import Any

# Force IPv4 (the IPv6 path hangs on Windows / JioFiber).
_orig_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, family=0, type=0, proto=0, flags=0: _orig_getaddrinfo(
    h, p, socket.AF_INET, type, proto, flags
)

# Ensure bot/ is on sys.path so app imports work whether run from repo root or bot/.
_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_HERE)
_BOT_DIR = os.path.join(_REPO_ROOT, "bot")
for _p in (_BOT_DIR, _REPO_ROOT):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.candles_store import _recent_trading_days, upsert_candles_5m  # noqa: E402
from app.db import get_sessionmaker  # noqa: E402
from app.market_clock import IST  # noqa: E402
from app.paper.fills import Bar  # noqa: E402
from app.universe import NIFTY50  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("backfill_candles_5m")

BASE_URL = "https://api.upstox.com/v3/historical-candle/{key}/minutes/5/{to_date}/{from_date}"
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


def _to_bar(candle: list[Any]) -> Bar:
    ts = datetime.fromisoformat(candle[0])
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=IST)
    return Bar(
        ts=ts,
        open=Decimal(str(candle[1])),
        high=Decimal(str(candle[2])),
        low=Decimal(str(candle[3])),
        close=Decimal(str(candle[4])),
        volume=int(candle[5]),
    )


def fetch_symbol_bars(
    token: str,
    symbol: str,
    instrument_key: str,
    from_date: date,
    to_date: date,
    retries: int = 2,
    backoff_s: float = 1.0,
) -> list[Bar]:
    encoded_key = instrument_key.replace("|", "%7C")
    url = BASE_URL.format(
        key=encoded_key,
        to_date=to_date.strftime("%Y-%m-%d"),
        from_date=from_date.strftime("%Y-%m-%d"),
    )
    req = urllib.request.Request(  # noqa: S310
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "Project-Vantage/1.0",
        },
    )

    for attempt in range(retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:  # noqa: S310
                data = json.loads(resp.read().decode("utf-8"))
            raw_candles = (data.get("data") or {}).get("candles") or []
            # Upstox returns candles newest first; reverse to chronological order
            raw_candles.reverse()
            return [_to_bar(c) for c in raw_candles]
        except urllib.error.HTTPError as exc:
            if exc.code not in RETRY_STATUSES or attempt == retries:
                log.error("fetch %s failed: HTTP %d", symbol, exc.code)
                raise
            log.warning("HTTP %d on %s, retry %d/%d...", exc.code, symbol, attempt + 1, retries)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt == retries:
                log.error("network error on %s: %s", symbol, exc)
                raise
            log.warning("network error on %s, retry %d/%d: %s", symbol, attempt + 1, retries, exc)
        time.sleep(backoff_s * (attempt + 1))
    return []


def run_backfill(
    token: str,
    sessions: int = 5,
    symbols: dict[str, str] | None = None,
    dry_run: bool = False,
) -> int:
    today = datetime.now(IST).date()
    days = _recent_trading_days(today, sessions)
    if not days:
        log.error("could not find %d completed trading days before %s", sessions, today)
        return 0

    from_date = min(days)
    to_date = max(days)
    log.info(
        "Backfill target: %d sessions from %s to %s (%s)",
        len(days),
        from_date,
        to_date,
        ", ".join(d.strftime("%Y-%m-%d") for d in sorted(days)),
    )

    universe = symbols or NIFTY50
    log.info("Processing %d symbols from universe...", len(universe))

    sessionmaker = get_sessionmaker()
    total_bars = 0
    t0 = time.time()

    for idx, (sym, key) in enumerate(universe.items(), 1):
        try:
            bars = fetch_symbol_bars(token, sym, key, from_date, to_date)
            # Filter to bars falling on the target trading days
            target_dates = set(days)
            valid_bars = [b for b in bars if b.ts.astimezone(IST).date() in target_dates]

            if not dry_run and valid_bars:
                with sessionmaker() as db_session:
                    pairs = [(sym, b) for b in valid_bars]
                    upsert_candles_5m(db_session, pairs)
                    db_session.commit()

            total_bars += len(valid_bars)
            log.info(
                "[%2d/%2d] %-12s: %3d bars fetched%s",
                idx,
                len(universe),
                sym,
                len(valid_bars),
                " (dry run)" if dry_run else " -> saved",
            )
            time.sleep(0.15)  # gentle pacing
        except Exception as exc:
            log.error("Failed backfill for %s: %s", sym, exc)

    elapsed = time.time() - t0
    log.info(
        "Backfill complete in %.1fs: %d total 5m bars across %d symbols",
        elapsed,
        total_bars,
        len(universe),
    )
    return total_bars


def main() -> None:
    parser = argparse.ArgumentParser(description="Backfill 5-minute candles from Upstox history")
    parser.add_argument(
        "--sessions", type=int, default=5, help="Number of completed sessions (default: 5)"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Fetch only, do not write to database"
    )
    parser.add_argument(
        "--symbol", type=str, default=None, help="Backfill a single symbol only (e.g. RELIANCE)"
    )
    args = parser.parse_args()

    token = os.environ.get("UPSTOX_ANALYTICS_TOKEN")
    if not token:
        print("ERROR: UPSTOX_ANALYTICS_TOKEN is not set in environment.", file=sys.stderr)
        sys.exit(1)

    if not args.dry_run and not os.environ.get("DATABASE_URL"):
        print("ERROR: DATABASE_URL is not set in environment.", file=sys.stderr)
        sys.exit(1)

    symbols = None
    if args.symbol:
        sym = args.symbol.upper()
        if sym not in NIFTY50:
            print(f"ERROR: {sym} not in NIFTY50 universe.", file=sys.stderr)
            sys.exit(1)
        symbols = {sym: NIFTY50[sym]}

    run_backfill(token, sessions=args.sessions, symbols=symbols, dry_run=args.dry_run)


if __name__ == "__main__":
    main()
