"""WP-20: the Upstox bar source, with the network replaced by a fake fetch."""

import json
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi import HTTPException

from app.market_clock import IST
from app.settings import Settings
from app.tick_api import get_bar_source
from app.universe import NIFTY50
from app.upstox_bars import BarSourceError, HttpStatusError, UpstoxBarSource

TOKEN = "SECRET-TOKEN-123"
KEYS = {"AAA": "NSE_EQ|INE000000001", "BBB": "NSE_EQ|INE000000002"}
AFTER = datetime(2026, 11, 16, 10, 0, tzinfo=IST)
UPTO = datetime(2026, 11, 16, 10, 3, tzinfo=IST)


def _candle(hh, mm):
    return [f"2026-11-16T{hh:02d}:{mm:02d}:00+05:30", 100.5, 101.0, 99.5, 100.75, 1000, 0]


def _payload(candles):
    return json.dumps({"status": "success", "data": {"candles": candles}}).encode()


def _session():
    # The API returns the newest candle first; 10:03 is still in progress at UPTO.
    return _payload([_candle(10, 3), _candle(10, 2), _candle(10, 1), _candle(10, 0)])


def _source(fetch, instruments=KEYS, **kwargs):
    return UpstoxBarSource(TOKEN, instruments, fetch=fetch, sleep=lambda s: None, **kwargs)


def test_returns_completed_bars_after_the_cursor_in_time_then_symbol_order():
    bars = _source(lambda url, token: _session()).bars_between(AFTER, UPTO)
    assert [(s, b.ts.minute) for s, b in bars] == [("AAA", 1), ("BBB", 1), ("AAA", 2), ("BBB", 2)]


def test_bar_values_are_decimal_and_timezone_aware():
    _, bar = _source(lambda url, token: _session(), {"AAA": KEYS["AAA"]}).bars_between(
        AFTER, UPTO
    )[0]
    assert (bar.open, bar.high, bar.low, bar.close) == (
        Decimal("100.5"),
        Decimal("101.0"),
        Decimal("99.5"),
        Decimal("100.75"),
    )
    assert bar.volume == 1000
    assert bar.ts.utcoffset() is not None


def test_the_url_encodes_the_pipe_and_the_token_is_passed_to_fetch():
    seen = []

    def fetch(url, token):
        seen.append((url, token))
        return _session()

    _source(fetch, {"AAA": KEYS["AAA"]}).bars_between(AFTER, UPTO)
    url, token = seen[0]
    assert "NSE_EQ%7CINE000000001" in url and "|" not in url
    assert token == TOKEN


def test_an_empty_session_returns_no_bars():
    assert _source(lambda url, token: _payload([])).bars_between(AFTER, UPTO) == []


def test_a_429_is_retried_with_backoff():
    calls, sleeps = [], []

    def fetch(url, token):
        calls.append(url)
        if len(calls) == 1:
            raise HttpStatusError(429)
        return _session()

    source = UpstoxBarSource(TOKEN, {"AAA": KEYS["AAA"]}, fetch=fetch, sleep=sleeps.append)
    assert len(source.bars_between(AFTER, UPTO)) == 2
    assert len(calls) == 2 and sleeps == [1.0]


def test_it_gives_up_after_the_retries_without_leaking_the_token():
    calls, sleeps = [], []

    def fetch(url, token):
        calls.append(url)
        raise HttpStatusError(503)

    source = UpstoxBarSource(TOKEN, {"AAA": KEYS["AAA"]}, fetch=fetch, sleep=sleeps.append)
    with pytest.raises(BarSourceError) as err:
        source.bars_between(AFTER, UPTO)
    assert "HTTP 503" in str(err.value) and TOKEN not in str(err.value)
    assert len(calls) == 3 and sleeps == [1.0, 2.0]


def test_a_401_fails_at_once_without_retrying():
    calls = []

    def fetch(url, token):
        calls.append(url)
        raise HttpStatusError(401)

    with pytest.raises(BarSourceError, match="HTTP 401"):
        _source(fetch, {"AAA": KEYS["AAA"]}).bars_between(AFTER, UPTO)
    assert len(calls) == 1


def test_a_network_error_is_retried_then_reported_by_name():
    def fetch(url, token):
        raise TimeoutError

    with pytest.raises(BarSourceError, match="TimeoutError"):
        _source(fetch, {"AAA": KEYS["AAA"]}).bars_between(AFTER, UPTO)


def test_one_failing_symbol_fails_the_whole_call():
    def fetch(url, token):
        if "INE000000002" in url:
            raise HttpStatusError(404)
        return _session()

    with pytest.raises(BarSourceError, match="BBB: HTTP 404"):
        _source(fetch).bars_between(AFTER, UPTO)


def test_an_unexpected_payload_is_an_error_not_an_empty_result():
    with pytest.raises(BarSourceError, match="unexpected response"):
        _source(lambda url, token: b"{}", {"AAA": KEYS["AAA"]}).bars_between(AFTER, UPTO)




def test_the_tick_api_builds_the_bar_source_only_when_the_token_is_set():
    assert isinstance(get_bar_source(Settings(upstox_analytics_token=TOKEN)), UpstoxBarSource)
    with pytest.raises(HTTPException) as err:
        get_bar_source(Settings(upstox_analytics_token=None))
    assert err.value.status_code == 503


def test_nifty50_has_fifty_unique_nse_equity_keys():
    assert len(NIFTY50) == 50
    assert len(set(NIFTY50.values())) == 50
    assert all(k.startswith("NSE_EQ|INE") and len(k) == 19 for k in NIFTY50.values())