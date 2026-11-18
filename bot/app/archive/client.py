"""WP-24: Upstox historical candles API client with 30-day chunking and pacing."""

import json
import logging
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from app.archive.models import ArchiveInterval, HistoricalBar
from app.market_clock import IST

# Force IPv4 (the IPv6 path hangs on Windows / JioFiber).
_orig_getaddrinfo = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, family=0, type=0, proto=0, flags=0: _orig_getaddrinfo(
    h, p, socket.AF_INET, type, proto, flags
)

log = logging.getLogger(__name__)

BASE_HISTORICAL_URL = "https://api.upstox.com/v3/historical-candle"
RETRYABLE_STATUSES = frozenset({429, 500, 502, 503, 504})


def date_chunks(from_date: date, to_date: date, max_days: int) -> list[tuple[date, date]]:
    """Split [from_date, to_date] into contiguous chunks of at most max_days calendar days.

    Upstox historical intraday endpoint caps requests at 30 days (Check 12).
    Returns list of (chunk_from, chunk_to) in chronological order.
    """
    if from_date > to_date:
        raise ValueError(f"from_date ({from_date}) cannot be after to_date ({to_date})")
    if max_days < 1:
        raise ValueError(f"max_days must be >= 1, got {max_days}")

    chunks: list[tuple[date, date]] = []
    current_start = from_date
    while current_start <= to_date:
        current_end = min(to_date, current_start + timedelta(days=max_days - 1))
        chunks.append((current_start, current_end))
        current_start = current_end + timedelta(days=1)
    return chunks


class UpstoxHistoricalClient:
    """Client for fetching historical candles from Upstox."""

    def __init__(
        self,
        token: str,
        base_url: str = BASE_HISTORICAL_URL,
        timeout: float = 30.0,
        pacing_s: float = 0.15,
        max_retries: int = 3,
        backoff_s: float = 1.0,
        user_agent: str = "Project-Vantage/1.0",
    ) -> None:
        if not token or not token.strip():
            raise ValueError("Upstox token cannot be empty")
        self._token = token.strip()
        self._base_url = base_url.rstrip("/")
        self._timeout = timeout
        self._pacing_s = pacing_s
        self._max_retries = max_retries
        self._backoff_s = backoff_s
        self._user_agent = user_agent

    def build_url(
        self,
        instrument_key: str,
        unit: str,
        interval: str,
        from_date: date,
        to_date: date,
    ) -> str:
        """Build Upstox historical endpoint URL.

        Format: {base}/{encoded_key}/{unit}/{interval}/{to_date}/{from_date}
        Note: to_date (newer) comes before from_date (older) in Upstox V3 API.
        """
        encoded_key = instrument_key.replace("|", "%7C")
        to_str = to_date.strftime("%Y-%m-%d")
        from_str = from_date.strftime("%Y-%m-%d")
        return f"{self._base_url}/{encoded_key}/{unit}/{interval}/{to_str}/{from_str}"

    def fetch_chunk(
        self,
        instrument_key: str,
        unit: str,
        interval: str,
        from_date: date,
        to_date: date,
    ) -> list[HistoricalBar]:
        """Fetch raw candles for a single date chunk and return in chronological order."""
        url = self.build_url(instrument_key, unit, interval, from_date, to_date)
        req = urllib.request.Request(  # noqa: S310
            url,
            headers={
                "Accept": "application/json",
                "Authorization": f"Bearer {self._token}",
                "User-Agent": self._user_agent,
            },
        )

        for attempt in range(self._max_retries + 1):
            try:
                with urllib.request.urlopen(req, timeout=self._timeout) as resp:  # noqa: S310
                    payload = json.loads(resp.read().decode("utf-8"))
                if payload.get("status") != "success" and "errors" in payload:
                    log.error(
                        "Upstox API returned error for key=%s %s/%s [%s..%s]: %s",
                        instrument_key,
                        unit,
                        interval,
                        from_date,
                        to_date,
                        payload.get("errors"),
                    )
                raw_candles = (payload.get("data") or {}).get("candles") or []
                # Upstox returns newest candles first; reverse to chronological order
                raw_candles.reverse()
                return [HistoricalBar.from_raw_candle(c) for c in raw_candles]
            except urllib.error.HTTPError as exc:
                if exc.code not in RETRYABLE_STATUSES or attempt == self._max_retries:
                    log.error(
                        "Upstox fetch failed (HTTP %d) for key=%s %s/%s [%s..%s]",
                        exc.code,
                        instrument_key,
                        unit,
                        interval,
                        from_date,
                        to_date,
                    )
                    raise
                wait = self._backoff_s * (2**attempt)
                log.warning(
                    "HTTP %d on %s (%s/%s), retry %d/%d in %.1fs...",
                    exc.code,
                    instrument_key,
                    unit,
                    interval,
                    attempt + 1,
                    self._max_retries,
                    wait,
                )
                time.sleep(wait)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt == self._max_retries:
                    log.error(
                        "Network error for key=%s %s/%s [%s..%s]: %s",
                        instrument_key,
                        unit,
                        interval,
                        from_date,
                        to_date,
                        exc,
                    )
                    raise
                wait = self._backoff_s * (2**attempt)
                log.warning(
                    "Network error on %s, retry %d/%d in %.1fs: %s",
                    instrument_key,
                    attempt + 1,
                    self._max_retries,
                    wait,
                    exc,
                )
                time.sleep(wait)

        return []

    def fetch_symbol_history(
        self,
        symbol: str,
        instrument_key: str,
        interval: str,
        from_date: date,
        to_date: date,
        on_chunk_fetched: Callable[[int, int, list[HistoricalBar]], Any] | None = None,
    ) -> list[HistoricalBar]:
        """Fetch historical bars across [from_date, to_date] using 30-day chunking."""
        # Check that to_date is not today (historical endpoint returns 0 candles for today)
        today = datetime.now(IST).date()
        effective_to = min(to_date, today - timedelta(days=1)) if to_date >= today else to_date
        if from_date > effective_to:
            log.warning(
                "Requested window [%s..%s] has no completed market days before today (%s)",
                from_date,
                to_date,
                today,
            )
            return []

        unit, intv_str = ArchiveInterval.upstox_unit_interval(interval)
        max_chunk = ArchiveInterval.max_chunk_days(interval)

        chunks = date_chunks(from_date, effective_to, max_chunk)
        log.info(
            "Fetching %s (%s) interval %s: %d chunks across [%s..%s]",
            symbol,
            instrument_key,
            interval,
            len(chunks),
            from_date,
            effective_to,
        )

        all_bars_by_ts: dict[datetime, HistoricalBar] = {}
        for idx, (c_from, c_to) in enumerate(chunks, 1):
            bars = self.fetch_chunk(instrument_key, unit, intv_str, c_from, c_to)
            for bar in bars:
                all_bars_by_ts[bar.ts] = bar

            if on_chunk_fetched is not None:
                on_chunk_fetched(idx, len(chunks), bars)

            if idx < len(chunks) and self._pacing_s > 0:
                time.sleep(self._pacing_s)

        # Sort chronologically
        sorted_bars = [all_bars_by_ts[ts] for ts in sorted(all_bars_by_ts.keys())]
        log.info(
            "Fetched %s %s: total %d bars (%d unique candles)",
            symbol,
            interval,
            len(sorted_bars),
            len(all_bars_by_ts),
        )
        return sorted_bars
