"""WP-01 check 12: Upstox history depth and per-request range cap (RELIANCE).
Reads UPSTOX_ANALYTICS_TOKEN from the environment.
Writes scripts/_scratch/depth_results.txt (gitignored)."""
import datetime as dt
import json
import os
import socket
import time
import urllib.error
import urllib.request

# Force IPv4 (the IPv6 path hangs on this PC).
_orig = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, family=0, type=0, proto=0, flags=0: _orig(
    h, p, socket.AF_INET, type, proto, flags
)

TOKEN = os.environ["UPSTOX_ANALYTICS_TOKEN"]
KEY = "NSE_EQ%7CINE002A01018"  # RELIANCE
BASE = "https://api.upstox.com/v3/historical-candle/"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_scratch", "depth_results.txt")


def fetch(interval, to_date, from_date):
    url = f"{BASE}{KEY}/minutes/{interval}/{to_date}/{from_date}"
    req = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + TOKEN,
            "User-Agent": "Project-Vantage-spike/1.0",
        },
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read()
    except Exception as e:
        return f"ERR {type(e).__name__}"
    ms = int((time.time() - t0) * 1000)
    try:
        j = json.loads(body)
    except ValueError:
        return f"{code} non-json {ms}ms"
    c = (j.get("data") or {}).get("candles") or []
    if c:
        return f"{code} n={len(c)} oldest={c[-1][0][:16]} newest={c[0][0][:16]} {ms}ms"
    return f"{code} n=0 {body[:200]!r} {ms}ms"


lines = []


def log(s):
    print(s)
    lines.append(s)


DEPTH_DAYS = [
    "2026-11-06", "2025-11-07", "2024-11-08", "2023-11-08",
    "2022-11-09", "2022-01-03", "2021-12-31", "2021-11-08",
]
log("== depth: one trading day per request ==")
for interval in (1, 5, 15):
    for d in DEPTH_DAYS:
        log(f"{interval}m {d}: " + fetch(interval, d, d))
        time.sleep(0.3)

END = dt.date(2026, 11, 6)
log("== range cap: window ending 2026-11-06 ==")
for interval in (1, 5, 15):
    for span in (5, 30, 45, 95):
        frm = END - dt.timedelta(days=span)
        log(f"{interval}m {span}d ({frm}..{END}): " + fetch(interval, END, frm))
        time.sleep(0.3)

os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, "w", encoding="utf-8") as f:
    f.write("\n".join(lines) + "\n")