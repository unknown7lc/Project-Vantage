"""Throwaway WP-01 spike service. Owns nothing permanent: it only answers
/health (cold-start and uptime timing) and /ip (Render outbound IP, check 16)."""
import time
import urllib.request
from datetime import datetime, timezone

from fastapi import FastAPI

STARTED = time.time()
app = FastAPI(title="vantage-spike-hello")


@app.get("/health")
def health():
    return {
        "ok": True,
        "started_at_utc": datetime.fromtimestamp(STARTED, timezone.utc).isoformat(),
        "uptime_s": round(time.time() - STARTED, 1),
        "now_utc": datetime.now(timezone.utc).isoformat(),
    }


@app.get("/ip")
def outbound_ip():
    with urllib.request.urlopen("https://api.ipify.org", timeout=10) as r:
        return {"outbound_ip": r.read().decode().strip(),
                "now_utc": datetime.now(timezone.utc).isoformat()}
