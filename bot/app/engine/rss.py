"""Process memory readings for the per-tick log line (target about 250 MB RSS, D-019).

Reads /proc/self/status on Linux (Railway) with no extra dependency; returns None on other
systems such as Windows. Values are MiB (kB / 1024), close enough to the MB Railway bills.
"""

from pathlib import Path

PROC_STATUS = Path("/proc/self/status")
RSS_WARN_MB = 250


def _kb_field(text: str, name: str) -> int | None:
    for line in text.splitlines():
        if line.startswith(name + ":"):
            parts = line.split()
            if len(parts) >= 2 and parts[1].isdigit():
                return round(int(parts[1]) / 1024)
    return None


def read_rss_mb(status_path: Path = PROC_STATUS) -> tuple[int | None, int | None]:
    """(current, peak) resident memory in MB, or (None, None) where /proc is not available."""
    try:
        text = status_path.read_text()
    except OSError:
        return None, None
    return _kb_field(text, "VmRSS"), _kb_field(text, "VmHWM")


class FirstTick:
    """True exactly once per process: the first tick a freshly woken container handles."""

    def __init__(self) -> None:
        self._seen = False

    def check(self) -> bool:
        first = not self._seen
        self._seen = True
        return first


FIRST_TICK = FirstTick()


def _fmt(value: int | None) -> str:
    return "na" if value is None else str(value)


def format_tick_log(
    status: str,
    latency_ms: int,
    profiles: int,
    rss_mb: int | None,
    peak_mb: int | None,
    cold: bool,
) -> str:
    return (
        f"tick {status.lower()} ms={latency_ms} profiles={profiles} "
        f"rss_mb={_fmt(rss_mb)} hwm_mb={_fmt(peak_mb)} cold={int(cold)}"
    )


def over_budget(rss_mb: int | None) -> bool:
    return rss_mb is not None and rss_mb > RSS_WARN_MB