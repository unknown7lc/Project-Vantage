"""One-off: send one HMAC-signed POST /api/v1/tick to the Railway bot, as the Worker will.

Needs TICK_HMAC_SECRET in the environment (never printed)."""

import hashlib
import hmac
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

URL = "https://project-vantage-production.up.railway.app/api/v1/tick"
SECRET = os.environ["TICK_HMAC_SECRET"]

body = b""
ts = int(time.time())
sig = hmac.new(SECRET.encode(), str(ts).encode() + b"." + body, hashlib.sha256).hexdigest()
req = urllib.request.Request(
    URL,
    data=body,
    method="POST",
    headers={
        "X-Tick-Timestamp": str(ts),
        "X-Tick-Signature": sig,
        "User-Agent": "Project-Vantage-tick-check/1.0",
    },
)
started = time.time()
try:
    with urllib.request.urlopen(req, timeout=120) as r:
        print(r.status, r.read().decode(), f"({time.time() - started:.1f}s)")
except urllib.error.HTTPError as e:
    print(e.code, e.read()[:300].decode(errors="replace"), f"({time.time() - started:.1f}s)")