"""News normalization: HTML stripping, URL canonicalization, timestamp normalization."""

import contextlib
import email.utils
import hashlib
import html
import re
import urllib.parse
import uuid
from datetime import UTC, datetime

from app.news.models import NormalizedNewsItem, RawNewsItem

# Tracking and marketing query parameters to strip during URL canonicalization
TRACKING_QUERY_PARAMS = frozenset({
    "utm_source",
    "utm_medium",
    "utm_campaign",
    "utm_term",
    "utm_content",
    "ref",
    "ref_src",
    "fbclid",
    "gclid",
    "trk",
    "platform",
    "feed",
    "cmpid",
    "from",
    "source",
    "ocid",
    "guccounter",
    "guce_referrer",
})


def clean_html(text: str | None) -> str:
    """Strips HTML tags, unescapes entities, and collapses redundant whitespace."""
    if not text:
        return ""
    # Strip HTML tags
    clean = re.sub(r"<[^>]+>", " ", text)
    # Unescape HTML entities (&amp;, &quot;, &#39;, &nbsp;, etc.)
    clean = html.unescape(clean)
    # Collapse whitespace
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def canonicalize_url(raw_url: str | None) -> str | None:
    """Canonicalizes a URL by normalizing scheme/netloc and stripping tracking parameters."""
    if not raw_url or not raw_url.strip():
        return None

    try:
        parts = urllib.parse.urlsplit(raw_url.strip())
        if not parts.scheme or not parts.netloc:
            return raw_url.strip()

        scheme = parts.scheme.lower()
        netloc = parts.netloc.lower()

        # Strip standard port definitions
        if scheme == "http" and netloc.endswith(":80"):
            netloc = netloc[:-3]
        elif scheme == "https" and netloc.endswith(":443"):
            netloc = netloc[:-4]

        # Strip trailing slash from path if path has multiple characters
        path = parts.path
        if len(path) > 1 and path.endswith("/"):
            path = path[:-1]

        # Filter out tracking query parameters
        query_pairs = urllib.parse.parse_qsl(parts.query, keep_blank_values=False)
        cleaned_pairs = [
            (k, v) for k, v in query_pairs if k.lower() not in TRACKING_QUERY_PARAMS
        ]
        # Sort query pairs for deterministic hashing
        cleaned_pairs.sort(key=lambda x: x[0])
        clean_query = urllib.parse.urlencode(cleaned_pairs)

        # Drop fragments completely (#...)
        canonical = urllib.parse.urlunsplit((scheme, netloc, path, clean_query, ""))
        return canonical
    except Exception:
        return raw_url.strip()


def compute_sha256(text: str) -> str:
    """Computes SHA-256 hex digest of a string."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def parse_datetime(
    dt_val: str | datetime | None,
    fallback: datetime | None = None,
) -> datetime:
    """Parses various feed date formats (RFC 2822, ISO 8601) into timezone-aware UTC datetime."""
    if fallback is None:
        fallback = datetime.now(UTC)
    elif fallback.tzinfo is None:
        fallback = fallback.replace(tzinfo=UTC)

    if dt_val is None:
        return fallback

    if isinstance(dt_val, datetime):
        if dt_val.tzinfo is None:
            return dt_val.replace(tzinfo=UTC)
        return dt_val.astimezone(UTC)

    date_str = str(dt_val).strip()
    if not date_str:
        return fallback

    # Normalize named timezones common in Indian feeds (IST -> +0530)
    date_str = re.sub(r"\bIST\b", "+0530", date_str)

    # 1. Try RFC 2822 / RFC 822 (standard RSS pubDate)
    with contextlib.suppress(Exception):
        parsed_dt = email.utils.parsedate_to_datetime(date_str)
        if parsed_dt.tzinfo is None:
            return parsed_dt.replace(tzinfo=UTC)
        return parsed_dt.astimezone(UTC)

    # 2. Try ISO 8601 / RFC 3339 (standard Atom feed date)
    with contextlib.suppress(Exception):
        # Handle trailing Z
        iso_str = date_str.replace("Z", "+00:00")
        parsed_dt = datetime.fromisoformat(iso_str)
        if parsed_dt.tzinfo is None:
            return parsed_dt.replace(tzinfo=UTC)
        return parsed_dt.astimezone(UTC)

    # 3. Fallback
    return fallback


def normalize_news_item(
    raw: RawNewsItem,
    fetched_at: datetime | None = None,
    item_id: str | None = None,
) -> NormalizedNewsItem:
    """Normalizes raw news input, cleans markup, canonicalizes URL, and sets timestamps."""
    if fetched_at is None:
        fetched_at = datetime.now(UTC)
    elif fetched_at.tzinfo is None:
        fetched_at = fetched_at.replace(tzinfo=UTC)

    uid = item_id or f"news_{uuid.uuid4().hex[:12]}"
    cleaned_title = clean_html(raw.title)
    cleaned_summary = clean_html(raw.summary) if raw.summary else None
    cleaned_content = clean_html(raw.content) if raw.content else None

    canonical_url = canonicalize_url(raw.url)
    url_hash = compute_sha256(canonical_url) if canonical_url else None
    title_hash = compute_sha256(cleaned_title.lower())

    pub_val = raw.published_at or (raw.raw_payload.get("pubDate") if raw.raw_payload else None)
    published_at = parse_datetime(pub_val, fallback=fetched_at)

    return NormalizedNewsItem(
        id=uid,
        source=raw.source.strip(),
        title=cleaned_title,
        cleaned_title=cleaned_title,
        summary=cleaned_summary,
        content=cleaned_content,
        url=raw.url,
        canonical_url=canonical_url,
        url_hash=url_hash,
        title_hash=title_hash,
        published_at=published_at,
        fetched_at=fetched_at,
        category=raw.category,
    )
