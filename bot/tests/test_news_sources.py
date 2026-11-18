"""Tests for news sources: XML parsing of RSS 2.0 and Atom feeds, fetcher error isolation."""

import httpx

from app.news.models import NewsSource
from app.news.sources import NewsFetcher, parse_feed_xml

SAMPLE_RSS_2 = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:content="http://purl.org/rss/1.0/modules/content/">
  <channel>
    <title>Economic Times - Markets</title>
    <link>https://economictimes.com</link>
    <description>Latest financial news</description>
    <item>
      <title><![CDATA[Reliance Industries Q2 net profit rises 14% to Rs 19,000 crore]]></title>
      <link>https://economictimes.com/reliance-q2-earnings</link>
      <pubDate>Mon, 18 Nov 2026 10:30:00 +0530</pubDate>
      <description>Reliance reported gross refining margin improvements.</description>
      <content:encoded><![CDATA[<p>Full article text.</p>]]></content:encoded>
    </item>
    <item>
      <title>TCS signs $450M multi-year digital transformation pact</title>
      <link>https://economictimes.com/tcs-contract</link>
      <pubDate>Mon, 18 Nov 2026 11:15:00 +0530</pubDate>
      <description>TCS secured European enterprise customer mandate.</description>
    </item>
  </channel>
</rss>
"""

SAMPLE_ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom">
  <title>Corporate Announcements</title>
  <link href="https://example.com/feed"/>
  <updated>2026-11-18T12:00:00Z</updated>
  <entry>
    <title>Infosys completes share buyback program</title>
    <link rel="alternate" href="https://example.com/infosys-buyback"/>
    <id>urn:uuid:12345</id>
    <updated>2026-11-18T11:45:00Z</updated>
    <summary>Infosys extinguished 5 crore equity shares under open market buyback.</summary>
  </entry>
</feed>
"""


def test_parse_feed_xml_rss2():
    items = parse_feed_xml(SAMPLE_RSS_2, source_name="Economic Times", category="BUSINESS_NEWS")
    assert len(items) == 2

    i1 = items[0]
    assert i1.source == "Economic Times"
    assert "Reliance Industries Q2 net profit" in i1.title
    assert i1.url == "https://economictimes.com/reliance-q2-earnings"
    assert i1.published_at == "Mon, 18 Nov 2026 10:30:00 +0530"
    assert i1.raw_payload.get("pubDate") == "Mon, 18 Nov 2026 10:30:00 +0530"
    assert "Full article text" in (i1.content or "")

    i2 = items[1]
    assert "TCS signs $450M" in i2.title
    assert i2.url == "https://economictimes.com/tcs-contract"


def test_parse_feed_xml_atom():
    items = parse_feed_xml(SAMPLE_ATOM, source_name="NSE Announcements", category="EXCHANGE")
    assert len(items) == 1

    entry = items[0]
    assert entry.source == "NSE Announcements"
    assert entry.title == "Infosys completes share buyback program"
    assert entry.url == "https://example.com/infosys-buyback"
    assert entry.category == "EXCHANGE"
    assert entry.published_at == "2026-11-18T11:45:00Z"
    assert entry.raw_payload.get("pubDate") == "2026-11-18T11:45:00Z"


def test_parse_feed_xml_malformed_xml():
    malformed = "<rss><channel><item><title>Incomplete tag"
    items = parse_feed_xml(malformed, source_name="Broken Feed")
    assert items == []
    assert parse_feed_xml("", source_name="Empty") == []


def test_parse_feed_xml_resilient_to_broken_bytes():
    # Byte string containing invalid UTF-8 byte (\x80)
    broken_xml_bytes = (
        b"<?xml version=\"1.0\" encoding=\"utf-8\"?>"
        b"<rss version=\"2.0\"><channel><item>"
        b"<title>Special Dividend \x80 Payout Announced</title>"
        b"<link>https://example.com/div</link>"
        b"</item></channel></rss>"
    )
    items = parse_feed_xml(broken_xml_bytes, source_name="Legacy Feed")
    assert len(items) == 1
    assert "Special Dividend" in items[0].title


def test_fetcher_with_mock_client():
    def custom_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "error" in url_str:
            return httpx.Response(status_code=500)
        return httpx.Response(status_code=200, text=SAMPLE_RSS_2)

    transport = httpx.MockTransport(custom_handler)
    client = httpx.Client(transport=transport)

    fetcher = NewsFetcher()
    good_source = NewsSource(
        id="good_source",
        name="Good Feed",
        url="https://feed.test/rss",
    )
    items = fetcher.fetch_source(good_source, client=client)
    assert len(items) == 2
    assert "Reliance" in items[0].title

    bad_source = NewsSource(
        id="bad_source",
        name="Bad Feed",
        url="https://feed.test/error",
    )
    bad_items = fetcher.fetch_source(bad_source, client=client)
    assert bad_items == []


def test_fetch_all_isolates_failing_source():
    def custom_handler(request: httpx.Request) -> httpx.Response:
        url_str = str(request.url)
        if "bad" in url_str:
            raise httpx.ConnectTimeout("Connection timed out")
        return httpx.Response(status_code=200, text=SAMPLE_ATOM)

    fetcher = NewsFetcher()
    s1 = NewsSource(id="s1", name="Good Atom", url="https://feed.test/good")
    s2 = NewsSource(id="s2", name="Timeout Feed", url="https://feed.test/bad")

    # In fetch_all, pass custom mock client via monkeypatching httpx.Client
    real_client_init = httpx.Client.__init__

    def mock_init(self, *args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(custom_handler)
        real_client_init(self, *args, **kwargs)

    httpx.Client.__init__ = mock_init
    try:
        items, errors = fetcher.fetch_all([s1, s2])
        assert len(items) == 1
        assert items[0].title == "Infosys completes share buyback program"
        # s2 produced an isolated error without killing the process
        assert len(errors) == 1
        assert "Timeout Feed" in errors[0]
    finally:
        httpx.Client.__init__ = real_client_init
