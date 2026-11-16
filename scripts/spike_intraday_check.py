"""WP-20 pre-check: does Upstox's intraday 1-minute endpoint serve today's bars, and how fresh?
Reads UPSTOX_ANALYTICS_TOKEN (never printed). Samples RELIANCE six times, 15 s apart."""

import json
import os
import socket
import time
import urllib.error
import urllib.request
from datetime import datetime

# Force IPv4 (the IPv6 path hangs on this PC).
_orig = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, family=0, type=0, proto=0, flags=0: _orig(
    h, p, socket.AF_INET, type, proto, flags
)

TOKEN = os.environ["UPSTOX_ANALYTICS_TOKEN"]
URL = "https://api.upstox.com/v3/historical-candle/intraday/NSE_EQ%7CINE002A01018/minutes/1"


def fetch():
    req = urllib.request.Request(
        URL,
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + TOKEN,
            "User-Agent": "Project-Vantage-spike/1.0",
        },
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, None, int((time.time() - started) * 1000)
    except Exception as e:
        return type(e).__name__, None, int((time.time() - started) * 1000)
    try:
        candles = json.loads(body)["data"]["candles"]
    except (ValueError, KeyError, TypeError):
        candles = None
    return code, candles, int((time.time() - started) * 1000)


for i in range(6):
    code, candles, ms = fetch()
    now = datetime.now().astimezone()
    if not candles:
        print(f"[{i + 1}/6] {now:%H:%M:%S} status={code} candles={candles} {ms}ms")
    else:
        d = sorted(candles, key=lambda c: c[0])
        last = datetime.fromisoformat(d[-1][0])
        lag = int((now - last).total_seconds())
        print(
            f"[{i + 1}/6] {now:%H:%M:%S} status={code} n={len(d)} first={d[0][0][11:19]} "
            f"last={d[-1][0][11:19]} lag={lag}s last_volume={d[-1][5]} {ms}ms"
        )
    if i < 5:
        time.sleep(15)