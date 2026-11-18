"""News and announcement sources: feed registry and XML RSS/Atom parser."""

import logging
import xml.etree.ElementTree as ET
from collections.abc import Sequence

import httpx

from app.news.models import NewsSource, RawNewsItem

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "ProjectVantage/1.0 (+https://project-vantage.pages.dev)"

# Curated registry of verified, free, institutional Indian market RSS feeds
DEFAULT_NEWS_SOURCES: list[NewsSource] = [
    NewsSource(
        id="economic_times_markets",
        name="The Economic Times - Markets",
        url="https://economictimes.indiatimes.com/markets/stocks/rssfeeds/2146842.cms",
        source_type="RSS",
        category="BUSINESS_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="livemint_companies",
        name="LiveMint - Companies",
        url="https://www.livemint.com/rss/companies",
        source_type="RSS",
        category="BUSINESS_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="moneycontrol_stocks",
        name="Moneycontrol - Top News",
        url="https://www.moneycontrol.com/rss/MCtopnews.xml",
        source_type="RSS",
        category="BUSINESS_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="financial_express_markets",
        name="Financial Express - Markets",
        url="https://www.financialexpress.com/market/feed/",
        source_type="RSS",
        category="BUSINESS_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="business_standard_companies",
        name="Business Standard - Companies",
        url="https://www.business-standard.com/rss/companies-101.rss",
        source_type="RSS",
        category="BUSINESS_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="rbi_press_releases",
        name="Reserve Bank of India - Press Releases",
        url="https://www.rbi.org.in/pressreleases_rss.xml",
        source_type="RSS",
        category="REGULATOR",
        is_active=True,
    ),
    NewsSource(
        id="sebi_press_releases",
        name="SEBI - Press Releases",
        url="https://www.sebi.gov.in/sebirss.xml",
        source_type="RSS",
        category="REGULATOR",
        is_active=True,
    ),
    NewsSource(
        id="google_news_nifty50",
        name="Google News - NIFTY 50",
        url="https://news.google.com/rss/search?q=NIFTY+50+NSE+India+stocks&hl=en-IN&gl=IN&ceid=IN:en",
        source_type="RSS",
        category="GOOGLE_NEWS",
        is_active=True,
    ),
    NewsSource(
        id="google_news_earnings",
        name="Google News - Indian Corporate Earnings",
        url="https://news.google.com/rss/search?q=NSE+India+quarterly+results+earnings&hl=en-IN&gl=IN&ceid=IN:en",
        source_type="RSS",
        category="GOOGLE_NEWS",
        is_active=True,
    ),
]


def parse_feed_xml(
    xml_content: str | bytes,
    source_name: str,
    category: str = "BUSINESS_NEWS",
) -> list[RawNewsItem]:
    """Parses standard RSS 2.0 or Atom XML content into RawNewsItem instances."""
    items: list[RawNewsItem] = []
    if not xml_content:
        return items

    root = None
    try:
        root = ET.fromstring(xml_content)  # noqa: S314
    except ET.ParseError:
        # Fallback 1: If input is bytes, decode with replacement to strip broken bytes/encodings
        if isinstance(xml_content, bytes):
            try:
                decoded = xml_content.decode("utf-8", errors="replace")
                root = ET.fromstring(decoded)  # noqa: S314
            except ET.ParseError:
                try:
                    decoded = xml_content.decode("latin1", errors="replace")
                    root = ET.fromstring(decoded)  # noqa: S314
                except ET.ParseError as exc:
                    logger.warning("XML parsing failed for source %s: %s", source_name, exc)
                    return items
        else:
            logger.warning("XML parsing failed for source %s", source_name)
            return items

    if root is None:
        return items

    # Strip XML namespaces for uniform tag matching
    for elem in root.iter():
        if "}" in elem.tag:
            elem.tag = elem.tag.split("}", 1)[1]

    # Check for RSS 2.0 channel items
    channel = root.find("channel")
    if channel is not None:
        for item_elem in channel.findall("item"):
            title_elem = item_elem.find("title")
            title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
            if not title:
                continue

            link_elem = item_elem.find("link")
            link = link_elem.text.strip() if link_elem is not None and link_elem.text else None

            pub_elem = item_elem.find("pubDate")
            pub_date = pub_elem.text.strip() if pub_elem is not None and pub_elem.text else None

            desc_elem = item_elem.find("description")
            summary = desc_elem.text.strip() if desc_elem is not None and desc_elem.text else None

            content_elem = item_elem.find("encoded")
            content = (
                content_elem.text.strip()
                if content_elem is not None and content_elem.text
                else summary
            )

            raw = RawNewsItem(
                source=source_name,
                title=title,
                url=link,
                published_at=pub_date,
                summary=summary,
                content=content,
                category=category,
                raw_payload={"pubDate": pub_date},
            )
            items.append(raw)
        return items

    # Check for Atom feed entries
    for entry in root.findall("entry"):
        title_elem = entry.find("title")
        title = title_elem.text.strip() if title_elem is not None and title_elem.text else ""
        if not title:
            continue

        link = None
        for link_elem in entry.findall("link"):
            rel = link_elem.get("rel", "alternate")
            if rel in ("alternate", "") and link_elem.get("href"):
                link = link_elem.get("href")
                break

        updated_elem = entry.find("updated")
        if updated_elem is None:
            updated_elem = entry.find("published")
        pub_date = (
            updated_elem.text.strip()
            if updated_elem is not None and updated_elem.text
            else None
        )

        summary_elem = entry.find("summary")
        if summary_elem is None:
            summary_elem = entry.find("content")
        summary = (
            summary_elem.text.strip()
            if summary_elem is not None and summary_elem.text
            else None
        )

        raw = RawNewsItem(
            source=source_name,
            title=title,
            url=link,
            published_at=pub_date,
            summary=summary,
            content=summary,
            category=category,
            raw_payload={"pubDate": pub_date},
        )
        items.append(raw)

    return items


class NewsFetcher:
    """HTTP client for retrieving and parsing feeds with timeout and error isolation."""

    def __init__(
        self,
        user_agent: str = DEFAULT_USER_AGENT,
        timeout_sec: float = 10.0,
    ) -> None:
        self.user_agent = user_agent
        self.timeout_sec = timeout_sec

    def fetch_source(
        self,
        source: NewsSource,
        client: httpx.Client | None = None,
        raise_for_error: bool = False,
    ) -> list[RawNewsItem]:
        """Fetches a single news source feed."""
        if not source.is_active:
            return []

        headers = {
            "User-Agent": self.user_agent,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml",
        }

        should_close = False
        if client is None:
            client = httpx.Client(timeout=source.timeout_sec, follow_redirects=True)
            should_close = True

        try:
            resp = client.get(source.url, headers=headers)
            resp.raise_for_status()
            return parse_feed_xml(resp.content, source_name=source.name, category=source.category)
        except Exception as exc:
            logger.warning("Failed to fetch feed '%s' (%s): %s", source.name, source.url, exc)
            if raise_for_error:
                raise
            return []
        finally:
            if should_close:
                client.close()

    def fetch_all(
        self,
        sources: Sequence[NewsSource] | None = None,
    ) -> tuple[list[RawNewsItem], list[str]]:
        """Fetches all active news sources, isolating errors per feed."""
        src_list = sources or [s for s in DEFAULT_NEWS_SOURCES if s.is_active]
        all_items: list[RawNewsItem] = []
        errors: list[str] = []

        with httpx.Client(timeout=self.timeout_sec, follow_redirects=True) as client:
            for src in src_list:
                try:
                    items = self.fetch_source(src, client=client, raise_for_error=True)
                    all_items.extend(items)
                except Exception as exc:
                    err_msg = f"{src.name}: {exc}"
                    errors.append(err_msg)
                    logger.error("Error during feed fetch for '%s': %s", src.name, exc)

        return all_items, errors
