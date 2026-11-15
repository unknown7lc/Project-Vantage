"""TEMPORARY (WP-01 checks 3, 4, 5, 16): probes that run inside the Railway container.

POST /api/v1/spike/probe is HMAC-signed exactly like /tick. Delete this file and its two lines
in main.py once the checks are recorded in docs/spike-report.md.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool

from app.db import get_engine
from app.engine.rss import read_rss_mb
from app.tick_api import require_tick_signature

router = APIRouter(prefix="/api/v1/spike")

STARTED = time.monotonic()
UPSTOX_HISTORY = "https://api.upstox.com/v3/historical-candle/"
BROWSER_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
OTHER_TARGETS = {
    "nse_home": "https://www.nseindia.com/",
    "nse_api": "https://www.nseindia.com/api/marketStatus",
    "nse_archive": "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv",
    "bse_home": "https://www.bseindia.com/",
}
DATE_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _get(url: str, headers: dict[str, str], limit: int = 2048) -> tuple[dict[str, Any], bytes]:
    started = time.monotonic()
    request = urllib.request.Request(url, headers=headers)  # noqa: S310 - constant https URLs
    try:
        with urllib.request.urlopen(request, timeout=15) as response:  # noqa: S310
            status, body = response.status, response.read(limit)
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "ms": _ms(started)}, b""
    except Exception as exc:
        return {"status": None, "error": type(exc).__name__, "ms": _ms(started)}, b""
    return {"status": status, "ms": _ms(started)}, body


def _ip() -> dict[str, Any]:
    info, body = _get("https://api.ipify.org", {"User-Agent": "Project-Vantage-spike"})
    ip = body.decode(errors="replace").strip()[:45] if info["status"] == 200 else None
    return {**info, "ip": ip}


def _neon() -> dict[str, Any]:
    engine = get_engine()
    engine.dispose()  # drop pooled sockets so the next connect is a real reconnect
    started = time.monotonic()
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        return {"ok": False, "error": type(exc).__name__, "ms": _ms(started)}
    return {"ok": True, "ms": _ms(started)}


def _upstox(keys: list[str], date: str, workers: int) -> dict[str, Any]:
    token = os.environ.get("UPSTOX_ANALYTICS_TOKEN")
    if not token:
        return {"error": "UPSTOX_ANALYTICS_TOKEN is not set on this service"}
    if not keys or not DATE_RE.fullmatch(date):
        return {"error": "keys or date missing"}
    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "User-Agent": "Project-Vantage-spike/1.0",
    }

    def one(key: str) -> dict[str, Any]:
        path = f"{key.replace('|', '%7C')}/minutes/1/{date}/{date}"
        info, body = _get(UPSTOX_HISTORY + path, headers, limit=1_000_000)
        if info["status"] == 200:
            try:
                info["candles"] = len(json.loads(body)["data"]["candles"])
            except (ValueError, KeyError, TypeError):
                info["candles"] = None
        return info

    started = time.monotonic()
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(one, keys))
    times = sorted(r["ms"] for r in rows)
    statuses: dict[str, int] = {}
    for row in rows:
        label = str(row["status"] if row["status"] is not None else row.get("error"))
        statuses[label] = statuses.get(label, 0) + 1
    return {
        "requests": len(rows),
        "workers": workers,
        "wall_ms": _ms(started),
        "statuses": statuses,
        "p50_ms": times[len(times) // 2],
        "p95_ms": times[max(0, int(len(times) * 0.95) - 1)],
        "max_ms": times[-1],
        "candles_total": sum(r.get("candles") or 0 for r in rows),
    }


def _others() -> dict[str, Any]:
    headers = {"User-Agent": BROWSER_UA, "Accept": "*/*", "Accept-Language": "en-US,en;q=0.9"}
    return {name: _get(url, headers)[0] for name, url in OTHER_TARGETS.items()}


def _run(payload: dict[str, Any]) -> dict[str, Any]:
    keys = [k for k in payload.get("keys", []) if isinstance(k, str)][:60]
    workers = min(max(int(payload.get("workers", 5)), 1), 10)
    result: dict[str, Any] = {
        "server_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "process_age_s": int(time.monotonic() - STARTED),
        "outbound": _ip(),
        "neon": _neon(),
        "upstox": _upstox(keys, str(payload.get("date", "")), workers),
        "others": _others(),
    }
    result["rss_mb"], result["hwm_mb"] = read_rss_mb()
    return result


@router.post("/probe", tags=["spike"])
async def probe(request: Request, _: None = Depends(require_tick_signature)) -> dict[str, Any]:
    payload = await request.json()
    return await run_in_threadpool(_run, payload if isinstance(payload, dict) else {})