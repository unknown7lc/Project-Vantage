"""WP-01 checks 3, 4, 5, 16: call the temporary /api/v1/spike/probe on the Railway bot.

Usage (from the repo root): python scripts/spike_railway_probe.py ROUNDS INTERVAL_SECONDS [DATE]
Needs TICK_HMAC_SECRET in the environment (same value as on Railway); it is never printed.
Appends every full result to scripts/_scratch/railway_probe.jsonl (gitignored).
"""

import csv
import hashlib
import hmac
import json
import os
import socket
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime

# Force IPv4 (the IPv6 path hangs on this PC).
_orig = socket.getaddrinfo
socket.getaddrinfo = lambda h, p, family=0, type=0, proto=0, flags=0: _orig(
    h, p, socket.AF_INET, type, proto, flags
)

URL = "https://project-vantage-production.up.railway.app/api/v1/spike/probe"
HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.path.join(HERE, "_scratch")
SECRET = os.environ["TICK_HMAC_SECRET"]


def load_keys():
    with open(os.path.join(SCRATCH, "ind_nifty50list.csv"), encoding="utf-8-sig") as f:
        return ["NSE_EQ|" + row["ISIN Code"].strip() for row in csv.DictReader(f)]


def call(body):
    ts = int(time.time())
    sig = hmac.new(SECRET.encode(), str(ts).encode() + b"." + body, hashlib.sha256).hexdigest()
    req = urllib.request.Request(
        URL,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-Tick-Timestamp": str(ts),
            "X-Tick-Signature": sig,
            "User-Agent": "Project-Vantage-spike/1.0",
        },
    )
    started = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            return r.status, json.loads(r.read()), time.time() - started
    except urllib.error.HTTPError as e:
        err = {"error": e.read()[:200].decode(errors="replace")}
        return e.code, err, time.time() - started
    except Exception as e:
        return None, {"error": type(e).__name__}, time.time() - started


def summary(code, data, secs):
    if code != 200:
        return f"HTTP {code} {data} ({secs:.1f}s)"
    up = data.get("upstox", {})
    others = ",".join(
        f"{k}:{v.get('status') or v.get('error')}" for k, v in data.get("others", {}).items()
    )
    return (
        f"{secs:.1f}s ip={data['outbound'].get('ip')} age={data['process_age_s']}s "
        f"rss={data.get('rss_mb')}MB neon={data['neon'].get('ms')}ms "
        f"upstox={up.get('statuses', up.get('error'))} p95={up.get('p95_ms')}ms "
        f"candles={up.get('candles_total')} others={others}"
    )


rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 1
interval = int(sys.argv[2]) if len(sys.argv) > 2 else 60
date = sys.argv[3] if len(sys.argv) > 3 else "2026-11-13"
body = json.dumps({"keys": load_keys(), "date": date, "workers": 5}).encode()
os.makedirs(SCRATCH, exist_ok=True)

for i in range(rounds):
    code, data, secs = call(body)
    stamp = datetime.now().strftime("%H:%M:%S")
    print(f"[{i + 1}/{rounds}] {stamp} {summary(code, data, secs)}", flush=True)
    with open(os.path.join(SCRATCH, "railway_probe.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps({"local": stamp, "http": code, "secs": round(secs, 1), "data": data}) + "\n")
    if i < rounds - 1:
        time.sleep(interval)