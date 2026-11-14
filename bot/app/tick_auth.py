"""WP-12: HMAC authentication for POST /api/v1/tick (the Cloudflare Worker is the only caller).

The Worker sends X-Tick-Timestamp (unix seconds) and X-Tick-Signature, the hex HMAC-SHA256 of
"<timestamp>.<raw body>" under TICK_HMAC_SECRET. Fails closed: no secret, no headers, a bad
signature or a clock skew above MAX_SKEW_SECONDS all mean "reject".
"""

import hashlib
import hmac
import time

MAX_SKEW_SECONDS = 90


def sign(secret: str, timestamp: int, body: bytes) -> str:
    message = str(timestamp).encode() + b"." + body
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify(
    secret: str | None,
    timestamp_header: str | None,
    signature_header: str | None,
    body: bytes,
    now: float | None = None,
) -> bool:
    if not secret or not timestamp_header or not signature_header:
        return False
    try:
        timestamp = int(timestamp_header)
    except ValueError:
        return False
    current = time.time() if now is None else now
    if abs(current - timestamp) > MAX_SKEW_SECONDS:
        return False
    expected = sign(secret, timestamp, body).encode()
    return hmac.compare_digest(expected, signature_header.strip().lower().encode())