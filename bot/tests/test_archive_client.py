"""Unit tests for app.archive.client."""

import json
import urllib.error
from datetime import date, timedelta
from decimal import Decimal
from io import BytesIO
from unittest.mock import MagicMock, patch

import pytest

from app.archive.client import UpstoxHistoricalClient, date_chunks
from app.market_clock import IST


def test_date_chunks_single_day():
    d = date(2026, 11, 10)
    chunks = date_chunks(d, d, max_days=30)
    assert chunks == [(d, d)]


def test_date_chunks_exact_30_days():
    d_start = date(2026, 1, 1)
    d_end = date(2026, 1, 30)  # exactly 30 calendar days inclusive
    chunks = date_chunks(d_start, d_end, max_days=30)
    assert chunks == [(d_start, d_end)]


def test_date_chunks_31_days():
    d_start = date(2026, 1, 1)
    d_end = date(2026, 1, 31)  # 31 calendar days
    chunks = date_chunks(d_start, d_end, max_days=30)
    assert len(chunks) == 2
    assert chunks[0] == (date(2026, 1, 1), date(2026, 1, 30))
    assert chunks[1] == (date(2026, 1, 31), date(2026, 1, 31))


def test_date_chunks_60_days():
    d_start = date(2026, 1, 1)
    d_end = date(2026, 3, 1)  # 60 days
    chunks = date_chunks(d_start, d_end, max_days=30)
    assert len(chunks) == 2
    assert chunks[0] == (date(2026, 1, 1), date(2026, 1, 30))
    assert chunks[1] == (date(2026, 1, 31), date(2026, 3, 1))
    # Contiguity check
    assert chunks[0][1] + timedelta(days=1) == chunks[1][0]


def test_date_chunks_two_years_contiguity():
    d_start = date(2024, 1, 1)
    d_end = date(2025, 12, 31)
    chunks = date_chunks(d_start, d_end, max_days=30)
    assert len(chunks) >= 24
    for i in range(len(chunks) - 1):
        c_from, c_to = chunks[i]
        assert (c_to - c_from).days + 1 <= 30
        assert c_to + timedelta(days=1) == chunks[i + 1][0]
    assert chunks[-1][1] == d_end


def test_date_chunks_invalid_args():
    with pytest.raises(ValueError, match="cannot be after"):
        date_chunks(date(2026, 11, 10), date(2026, 11, 5), max_days=30)
    with pytest.raises(ValueError, match="max_days must be >= 1"):
        date_chunks(date(2026, 11, 1), date(2026, 11, 5), max_days=0)


def test_client_init_and_url_builder():
    client = UpstoxHistoricalClient(token="mock_token_123")
    url = client.build_url(
        instrument_key="NSE_EQ|INE002A01018",
        unit="minutes",
        interval="1",
        from_date=date(2026, 10, 1),
        to_date=date(2026, 10, 30),
    )
    # Check key encoding
    assert "NSE_EQ%7CINE002A01018" in url
    # Check that to_date precedes from_date in path
    assert url.endswith("/minutes/1/2026-10-30/2026-10-01")


def test_client_empty_token_raises():
    with pytest.raises(ValueError, match="cannot be empty"):
        UpstoxHistoricalClient(token="")


def _make_http_response(payload: dict) -> MagicMock:
    body = json.dumps(payload).encode("utf-8")
    resp = MagicMock()
    resp.read.return_value = body
    resp.__enter__.return_value = resp
    resp.__exit__.return_value = None
    return resp


@patch("urllib.request.urlopen")
def test_client_fetch_chunk_reverses_newest_first(mock_urlopen):
    # Upstox returns newest first: candle 2 then candle 1
    c1 = ["2026-11-18T09:15:00+05:30", 100.0, 105.0, 99.0, 104.0, 500, 10]
    c2 = ["2026-11-18T09:20:00+05:30", 104.0, 106.0, 103.0, 105.0, 600, 20]
    raw_payload = {"status": "success", "data": {"candles": [c2, c1]}}
    mock_urlopen.return_value = _make_http_response(raw_payload)

    client = UpstoxHistoricalClient(token="tok")
    bars = client.fetch_chunk(
        "NSE_EQ|INE002A01018", "minutes", "5", date(2026, 11, 18), date(2026, 11, 18)
    )
    assert len(bars) == 2
    # Oldest first: c1 then c2
    assert bars[0].ts.astimezone(IST).minute == 15
    assert bars[1].ts.astimezone(IST).minute == 20
    assert bars[0].open == Decimal("100.0")
    assert bars[1].open == Decimal("104.0")


@patch("urllib.request.urlopen")
@patch("time.sleep")
def test_client_retry_on_429_then_succeed(mock_sleep, mock_urlopen):
    client = UpstoxHistoricalClient(token="tok", max_retries=2, backoff_s=0.1)

    c1 = ["2026-11-18T09:15:00+05:30", 100.0, 105.0, 99.0, 104.0, 500, 10]
    success_resp = _make_http_response({"status": "success", "data": {"candles": [c1]}})

    err_429 = urllib.error.HTTPError("http://url", 429, "Too Many Requests", {}, BytesIO(b"{}"))
    mock_urlopen.side_effect = [err_429, success_resp]

    bars = client.fetch_chunk(
        "NSE_EQ|INE002A01018", "minutes", "5", date(2026, 11, 18), date(2026, 11, 18)
    )
    assert len(bars) == 1
    assert mock_urlopen.call_count == 2
    mock_sleep.assert_called_once_with(0.1)


@patch("urllib.request.urlopen")
def test_client_fail_fast_on_401(mock_urlopen):
    client = UpstoxHistoricalClient(token="invalid_token", max_retries=3)
    err_401 = urllib.error.HTTPError("http://url", 401, "Unauthorized", {}, BytesIO(b"{}"))
    mock_urlopen.side_effect = err_401

    with pytest.raises(urllib.error.HTTPError):
        client.fetch_chunk(
            "NSE_EQ|INE002A01018", "minutes", "5", date(2026, 11, 18), date(2026, 11, 18)
        )
    assert mock_urlopen.call_count == 1


@patch("urllib.request.urlopen")
@patch("time.sleep")
def test_client_fetch_symbol_history_multi_chunk_and_dedupe(mock_sleep, mock_urlopen):
    client = UpstoxHistoricalClient(token="tok", pacing_s=0.05)

    # Chunk 1 (30 days) and Chunk 2 (10 days)
    # Candle on day 10, candle on day 20, and overlapping duplicate candle on day 20
    c1 = ["2026-01-10T09:15:00+05:30", 100.0, 105.0, 99.0, 102.0, 100, 0]
    c2 = ["2026-01-20T09:15:00+05:30", 102.0, 107.0, 101.0, 105.0, 200, 0]
    c3 = ["2026-02-05T09:15:00+05:30", 105.0, 110.0, 104.0, 108.0, 300, 0]

    resp1 = _make_http_response({"status": "success", "data": {"candles": [c2, c1]}})
    resp2 = _make_http_response({"status": "success", "data": {"candles": [c3, c2]}})
    mock_urlopen.side_effect = [resp1, resp2]

    # from 2026-01-01 to 2026-02-09 = 40 days -> 2 chunks
    bars = client.fetch_symbol_history(
        symbol="RELIANCE",
        instrument_key="NSE_EQ|INE002A01018",
        interval="1m",
        from_date=date(2026, 1, 1),
        to_date=date(2026, 2, 9),
    )
    # 3 unique candles, sorted chronologically
    assert len(bars) == 3
    assert bars[0].open == Decimal("100.0")
    assert bars[1].open == Decimal("102.0")
    assert bars[2].open == Decimal("105.0")
    assert mock_urlopen.call_count == 2
