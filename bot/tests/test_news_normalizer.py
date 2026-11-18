"""Tests for news normalizer: HTML stripping, URL canonicalization, and date parsing."""

from datetime import UTC, datetime

from app.news.models import RawNewsItem
from app.news.normalizer import (
    canonicalize_url,
    clean_html,
    compute_sha256,
    normalize_news_item,
    parse_datetime,
)


def test_clean_html_strips_tags_and_decodes_entities():
    raw_html = (
        "<p>Reliance Industries &amp; <b>BP</b> announce &#39;major&#39; "
        "discovery &quot;deepwater&quot;&nbsp;block.</p>"
    )
    cleaned = clean_html(raw_html)
    assert cleaned == "Reliance Industries & BP announce 'major' discovery \"deepwater\" block."


def test_clean_html_collapses_whitespace():
    assert clean_html("   Multiple   \n\t spaces   and lines  ") == "Multiple spaces and lines"
    assert clean_html(None) == ""
    assert clean_html("") == ""


def test_canonicalize_url_strips_tracking_params():
    url = "https://www.livemint.com/market/stock-news/reliance-q2?utm_source=twitter&utm_medium=social&utm_campaign=breaking&ref=homepage#comments"
    canonical = canonicalize_url(url)
    assert canonical == "https://www.livemint.com/market/stock-news/reliance-q2"


def test_canonicalize_url_sorts_query_params():
    url = "https://example.com/news?b=2&a=1&utm_medium=cpc"
    canonical = canonicalize_url(url)
    assert canonical == "https://example.com/news?a=1&b=2"


def test_canonicalize_url_normalizes_ports_and_trailing_slash():
    url = "https://news.google.com:443/articles/abc123/"
    canonical = canonicalize_url(url)
    assert canonical == "https://news.google.com/articles/abc123"


def test_canonicalize_url_handles_empty_and_invalid():
    assert canonicalize_url(None) is None
    assert canonicalize_url("") is None
    assert canonicalize_url("   ") is None
    assert canonicalize_url("not-a-valid-url") == "not-a-valid-url"


def test_compute_sha256():
    digest = compute_sha256("test-string")
    assert isinstance(digest, str)
    assert len(digest) == 64
    assert digest == compute_sha256("test-string")


def test_parse_datetime_rfc2822():
    # Standard RSS pubDate format
    rss_date = "Mon, 18 Nov 2026 09:30:00 +0530"
    parsed = parse_datetime(rss_date)
    assert parsed.tzinfo == UTC
    assert parsed.year == 2026
    assert parsed.month == 11
    assert parsed.day == 18
    # 09:30 +0530 = 04:00 UTC
    assert parsed.hour == 4
    assert parsed.minute == 0


def test_parse_datetime_ist_named_timezone():
    # Indian news feeds frequently output named 'IST' timezone
    rss_date = "Mon, 18 Nov 2026 10:30:00 IST"
    parsed = parse_datetime(rss_date)
    assert parsed.tzinfo == UTC
    assert parsed.year == 2026
    assert parsed.month == 11
    assert parsed.day == 18
    # 10:30 IST = 05:00 UTC
    assert parsed.hour == 5
    assert parsed.minute == 0


def test_parse_datetime_iso8601():
    # Standard Atom feed date format
    atom_date = "2026-11-18T14:15:30Z"
    parsed = parse_datetime(atom_date)
    assert parsed.tzinfo == UTC
    assert parsed.hour == 14
    assert parsed.minute == 15
    assert parsed.second == 30


def test_parse_datetime_fallback():
    fallback = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)
    assert parse_datetime(None, fallback=fallback) == fallback
    assert parse_datetime("invalid-date-string", fallback=fallback) == fallback


def test_normalize_news_item_creates_normalized_model():
    fetched_at = datetime(2026, 11, 18, 10, 0, 0, tzinfo=UTC)
    raw = RawNewsItem(
        source="Economic Times",
        title="<b>TCS</b> wins <i>$500M</i> cloud contract &amp; expansion",
        url="https://economictimes.com/tcs-contract?utm_source=rss&ref=top",
        published_at=datetime(2026, 11, 18, 8, 30, tzinfo=UTC),
        summary="<p>Detailed IT services contract win summary</p>",
        content="Full article content",
        category="BUSINESS_NEWS",
    )

    norm = normalize_news_item(raw, fetched_at=fetched_at, item_id="news_custom_01")
    assert norm.id == "news_custom_01"
    assert norm.source == "Economic Times"
    assert norm.title == "TCS wins $500M cloud contract & expansion"
    assert norm.summary == "Detailed IT services contract win summary"
    assert norm.canonical_url == "https://economictimes.com/tcs-contract"
    assert norm.url_hash == compute_sha256("https://economictimes.com/tcs-contract")
    assert norm.fetched_at == fetched_at
    assert norm.published_at == datetime(2026, 11, 18, 8, 30, tzinfo=UTC)


def test_normalize_news_item_parses_string_pubdate_and_payload():
    fetched_at = datetime(2026, 11, 18, 20, 0, 0, tzinfo=UTC)
    raw = RawNewsItem(
        source="LiveMint",
        title="Infosys announces share buyback completion",
        url="https://livemint.com/infy-buyback",
        published_at=None,
        raw_payload={"pubDate": "Mon, 18 Nov 2026 10:30:00 +0530"},
    )
    norm = normalize_news_item(raw, fetched_at=fetched_at)
    # Must parse from raw_payload pubDate, not fall back to fetched_at (20:00 UTC)
    assert norm.published_at == datetime(2026, 11, 18, 5, 0, 0, tzinfo=UTC)
