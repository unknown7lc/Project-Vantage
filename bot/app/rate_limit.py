"""Lightweight, memory-bounded sliding-window IP rate limiter."""

import time
from collections import OrderedDict, deque

from fastapi import Request


def get_client_ip(request: Request) -> str:
    """Extract trusted client IP from the rightmost X-Forwarded-For hop or socket peer."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        parts = [p.strip() for p in xff.split(",") if p.strip()]
        if parts:
            return parts[-1]
    if request.client and request.client.host:
        return request.client.host
    return "unknown"


class SlidingWindowLimiter:
    """Bounded per-key sliding-window rate limiter using monotonic timestamps."""

    def __init__(self, max_requests: int, window_seconds: float, max_keys: int = 2048) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.max_keys = max_keys
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._buckets.get(key)
        if bucket is None:
            bucket = deque()
            if len(self._buckets) >= self.max_keys:
                self._buckets.popitem(last=False)
            self._buckets[key] = bucket
        else:
            self._buckets.move_to_end(key)

        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return bucket

    def is_limited(self, key: str) -> bool:
        """Return True if key has already reached max_requests within the window."""
        now = time.monotonic()
        bucket = self._buckets.get(key)
        if not bucket:
            return False
        cutoff = now - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        return len(bucket) >= self.max_requests

    def allow(self, key: str) -> bool:
        """Record a hit and return True if within limit, False if rate-limited."""
        now = time.monotonic()
        bucket = self._prune(key, now)
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(now)
        return True

    def record(self, key: str) -> None:
        """Record a failure/event against key without checking limit."""
        now = time.monotonic()
        bucket = self._prune(key, now)
        bucket.append(now)

    def clear(self) -> None:
        """Reset all tracked buckets."""
        self._buckets.clear()


auth_failure_limiter = SlidingWindowLimiter(max_requests=5, window_seconds=60.0)
