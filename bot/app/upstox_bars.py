"""WP-20: Upstox bar source (read-only Analytics Token).

Implements the BarSource protocol (app.engine.ports) on the intraday 1-minute endpoint. Spike of
16 Nov 2026 from the Railway container: it serves today's CLOSED bars only (never the minute in
progress), a bar appears 17 to 32 s after its minute closes, a published bar does not change, a
call returns the whole session so far, and 50 calls a minute drew no 429.

All or nothing: if any symbol cannot be fetched the call raises, so the engine saves nothing and
its bar cursor cannot move past a gap.
"""

import json
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from app.paper.fills import Bar

INTRADAY_URL = "https://api.upstox.com/v3/historical-candle/intraday/{key}/minutes/1"
ONE_MINUTE = timedelta(minutes=1)
RETRY_STATUSES = frozenset({429, 500, 502, 503, 504})


class BarSourceError(Exception):
    """Bars for some symbol could not be fetched; the tick must save nothing."""


class HttpStatusError(Exception):
    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
        self.status = status


def urllib_fetch(url: str, token: str) -> bytes:
    request = urllib.request.Request(  # noqa: S310 - fixed https URL
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "Project-Vantage/1.0",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310
            return response.read()
    except urllib.error.HTTPError as exc:
        raise HttpStatusError(exc.code) from exc


def _to_bar(candle: list[Any]) -> Bar:
    ts = datetime.fromisoformat(candle[0])
    if ts.tzinfo is None:
        raise ValueError("naive candle timestamp")
    return Bar(
        ts=ts,
        open=Decimal(str(candle[1])),
        high=Decimal(str(candle[2])),
        low=Decimal(str(candle[3])),
        close=Decimal(str(candle[4])),
        volume=int(candle[5]),
    )


class UpstoxBarSource:
    def __init__(
        self,
        token: str,
        instruments: Mapping[str, str],
        *,
        fetch: Callable[[str, str], bytes] = urllib_fetch,
        workers: int = 5,
        retries: int = 2,
        backoff_s: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token
        self._instruments = dict(instruments)  # symbol -> "NSE_EQ|ISIN"
        self._fetch = fetch
        self._workers = workers
        self._retries = retries
        self._backoff_s = backoff_s
        self._sleep = sleep

    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        def one(item: tuple[str, str]) -> list[tuple[str, Bar]]:
            return self._symbol_bars(item[0], item[1], after, upto)

        with ThreadPoolExecutor(self._workers) as pool:
            chunks = list(pool.map(one, self._instruments.items()))
        bars = [item for chunk in chunks for item in chunk]
        bars.sort(key=lambda item: (item[1].ts, item[0]))
        return bars

    def _symbol_bars(
        self, symbol: str, key: str, after: datetime, upto: datetime
    ) -> list[tuple[str, Bar]]:
        raw = self._get(symbol, key)
        try:
            candles = json.loads(raw)["data"]["candles"]
            parsed = [_to_bar(candle) for candle in candles]
        except (ValueError, KeyError, IndexError, TypeError, ArithmeticError) as exc:
            raise BarSourceError(f"{symbol}: unexpected response") from exc
        return [(symbol, b) for b in parsed if after < b.ts and b.ts + ONE_MINUTE <= upto]

    def _get(self, symbol: str, key: str) -> bytes:
        url = INTRADAY_URL.format(key=key.replace("|", "%7C"))
        for attempt in range(self._retries + 1):
            try:
                return self._fetch(url, self._token)
            except HttpStatusError as exc:
                if exc.status not in RETRY_STATUSES or attempt == self._retries:
                    raise BarSourceError(f"{symbol}: HTTP {exc.status}") from exc
            except OSError as exc:
                if attempt == self._retries:
                    raise BarSourceError(f"{symbol}: {type(exc).__name__}") from exc
            self._sleep(self._backoff_s * (attempt + 1))
        raise AssertionError("unreachable")