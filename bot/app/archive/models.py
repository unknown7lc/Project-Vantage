"""WP-24: Data models and interval definitions for historical archive."""

from dataclasses import asdict, dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.market_clock import IST
from app.paper.fills import Bar

PAISE_PER_RUPEE = 100


@dataclass(frozen=True, slots=True)
class HistoricalBar:
    """One historical OHLCV bar with optional open interest.

    ts: bar open time (must be timezone-aware).
    open, high, low, close: Decimal prices.
    volume: traded volume (non-negative integer).
    oi: open interest (non-negative integer).
    """

    ts: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: int = 0
    oi: int = 0

    def __post_init__(self) -> None:
        if self.ts.tzinfo is None:
            raise ValueError("bar timestamp must be timezone-aware")
        if self.low > min(self.open, self.close) or self.high < max(self.open, self.close):
            msg = (
                f"inconsistent OHLC at {self.ts.isoformat()}: "
                f"O={self.open} H={self.high} L={self.low} C={self.close}"
            )
            raise ValueError(msg)
        if self.volume < 0:
            raise ValueError(f"volume cannot be negative: {self.volume}")
        if self.oi < 0:
            raise ValueError(f"open interest cannot be negative: {self.oi}")

    @property
    def open_paise(self) -> int:
        return int(round(self.open * PAISE_PER_RUPEE))

    @property
    def high_paise(self) -> int:
        return int(round(self.high * PAISE_PER_RUPEE))

    @property
    def low_paise(self) -> int:
        return int(round(self.low * PAISE_PER_RUPEE))

    @property
    def close_paise(self) -> int:
        return int(round(self.close * PAISE_PER_RUPEE))

    def to_bar(self) -> Bar:
        """Convert to app.paper.fills.Bar for consumption by paper broker and indicators."""
        return Bar(
            ts=self.ts,
            open=self.open,
            high=self.high,
            low=self.low,
            close=self.close,
            volume=self.volume,
        )

    @classmethod
    def from_bar(cls, bar: Bar, oi: int = 0) -> "HistoricalBar":
        return cls(
            ts=bar.ts,
            open=bar.open,
            high=bar.high,
            low=bar.low,
            close=bar.close,
            volume=bar.volume,
            oi=oi,
        )

    @classmethod
    def from_raw_candle(cls, candle: list[Any]) -> "HistoricalBar":
        """Parse raw Upstox candle: [timestamp_iso, open, high, low, close, volume, oi]."""
        ts = datetime.fromisoformat(candle[0])
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=IST)
        oi = int(float(candle[6])) if len(candle) > 6 and candle[6] is not None else 0
        volume = int(float(candle[5])) if len(candle) > 5 and candle[5] is not None else 0
        o_dec = Decimal(str(candle[1]))
        h_dec = Decimal(str(candle[2]))
        l_dec = Decimal(str(candle[3]))
        c_dec = Decimal(str(candle[4]))
        # Safety clamp against broker float rounding glitches at ingestion boundary
        safe_high = max(h_dec, o_dec, c_dec)
        safe_low = min(l_dec, o_dec, c_dec)
        return cls(
            ts=ts,
            open=o_dec,
            high=safe_high,
            low=safe_low,
            close=c_dec,
            volume=volume,
            oi=oi,
        )


class ArchiveInterval:
    """Interval mappings and limits for Upstox historical endpoints."""

    # Canonical interval -> (upstox unit, upstox interval string, max chunk calendar days)
    # Use 28 days for intraday minute intervals so chunks never exceed 1 month across Feb.
    _CONFIG: dict[str, tuple[str, str, int]] = {
        "1m": ("minutes", "1", 28),
        "5m": ("minutes", "5", 28),
        "15m": ("minutes", "15", 28),
        "30m": ("minutes", "30", 28),
        "1d": ("days", "1", 365),
        "1w": ("weeks", "1", 730),
        "1M": ("months", "1", 1825),
    }

    _ALIASES: dict[str, str] = {
        "1min": "1m",
        "5min": "5m",
        "15min": "15m",
        "30min": "30m",
        "day": "1d",
        "daily": "1d",
        "D": "1d",
        "week": "1w",
        "weekly": "1w",
        "W": "1w",
        "month": "1M",
        "monthly": "1M",
    }

    @classmethod
    def canonical(cls, interval: str) -> str:
        s = interval.strip()
        if s in cls._CONFIG:
            return s
        alias = cls._ALIASES.get(s)
        if alias:
            return alias
        raise ValueError(
            f"Unsupported interval: {interval!r}. Supported intervals: {sorted(cls._CONFIG.keys())}"
        )

    @classmethod
    def upstox_unit_interval(cls, interval: str) -> tuple[str, str]:
        c = cls.canonical(interval)
        unit, intv, _ = cls._CONFIG[c]
        return unit, intv

    @classmethod
    def max_chunk_days(cls, interval: str) -> int:
        """Max calendar days per API request for this interval.

        Intraday minutes enforces a 30-day cap per request (Check 12, UDAPI1148).
        """
        c = cls.canonical(interval)
        _, _, max_days = cls._CONFIG[c]
        return max_days


@dataclass(frozen=True, slots=True)
class ManifestFileEntry:
    """Metadata for one parquet file in the archive."""

    symbol: str
    interval: str
    file_path: str
    from_ts: str
    to_ts: str
    bar_count: int
    file_size_bytes: int
    sha256: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ManifestFileEntry":
        return cls(
            symbol=str(data["symbol"]),
            interval=str(data["interval"]),
            file_path=str(data["file_path"]),
            from_ts=str(data["from_ts"]),
            to_ts=str(data["to_ts"]),
            bar_count=int(data["bar_count"]),
            file_size_bytes=int(data["file_size_bytes"]),
            sha256=str(data["sha256"]),
        )


@dataclass(frozen=True, slots=True)
class ArchiveManifest:
    """Manifest describing all files and summary statistics of the archive."""

    archive_version: str
    generated_at: str
    universe: list[str]
    intervals: list[str]
    files: dict[str, ManifestFileEntry]
    total_bars: int
    total_size_bytes: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "archive_version": self.archive_version,
            "generated_at": self.generated_at,
            "universe": self.universe,
            "intervals": self.intervals,
            "total_bars": self.total_bars,
            "total_size_bytes": self.total_size_bytes,
            "files": {path: entry.to_dict() for path, entry in self.files.items()},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ArchiveManifest":
        files_dict = {
            p: ManifestFileEntry.from_dict(entry)
            for p, entry in (data.get("files") or {}).items()
        }
        return cls(
            archive_version=str(data.get("archive_version", "1.0")),
            generated_at=str(data.get("generated_at", "")),
            universe=list(data.get("universe") or []),
            intervals=list(data.get("intervals") or []),
            files=files_dict,
            total_bars=int(data.get("total_bars", 0)),
            total_size_bytes=int(data.get("total_size_bytes", 0)),
        )
