"""WP-01 check 11: NIFTY 50 keys, data start dates, and price-jump scan.
Reads scripts/_scratch/ind_nifty50list.csv and UPSTOX_ANALYTICS_TOKEN.
Writes scripts/_scratch/nifty50_check.txt (gitignored)."""
import csv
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
HERE = os.path.dirname(os.path.abspath(__file__))
SCRATCH = os.path.join(HERE, "_scratch")
BASE = "https://api.upstox.com/v3/historical-candle/"
JUMP = 0.12


def get(path):
    req = urllib.request.Request(
        BASE + path,
        headers={
            "Accept": "application/json",
            "Authorization": "Bearer " + TOKEN,
            "User-Agent": "Project-Vantage-spike/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read()
    except Exception as e:
        return None, f"ERR {type(e).__name__}"
    try:
        j = json.loads(body)
    except ValueError:
        return None, f"{code} non-json"
    c = (j.get("data") or {}).get("candles")
    if c is None:
        return None, f"{code} {body[:120]!r}"
    return c, str(code)


with open(os.path.join(SCRATCH, "ind_nifty50list.csv"), encoding="utf-8-sig") as f:
    rows = list(csv.DictReader(f))

out = []
flags = 0
for row in rows:
    sym, isin = row["Symbol"].strip(), row["ISIN Code"].strip()
    key = "NSE_EQ%7C" + isin
    daily, st = get(f"{key}/days/1/2026-11-06/2022-01-03")
    time.sleep(0.3)
    intra, _ = get(f"{key}/minutes/1/2026-11-06/2026-11-06")
    time.sleep(0.3)
    if not daily:
        line = f"{sym} {isin} DAILY FAIL {st}"
    else:
        d = sorted(daily, key=lambda c: c[0])
        worst = (0.0, "")
        for a, b in zip(d, d[1:]):
            if a[4]:
                ch = b[4] / a[4] - 1
                if abs(ch) > abs(worst[0]):
                    worst = (ch, b[0][:10])
        flag = ""
        if abs(worst[0]) >= JUMP:
            flag = " JUMP"
            flags += 1
        n1 = len(intra) if intra else 0
        line = (
            f"{sym} {isin} first={d[0][0][:10]} days={len(d)} "
            f"maxmove={worst[0] * 100:+.1f}% on {worst[1]} 1m={n1}{flag}"
        )
    print(line)
    out.append(line)

out.append(f"flags={flags}")
print(f"flags={flags}")
with open(os.path.join(SCRATCH, "nifty50_check.txt"), "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")