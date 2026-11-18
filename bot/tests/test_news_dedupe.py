"""Tests for news deduplication: exact URL hash, title hash, and fuzzy similarity."""

from datetime import UTC, datetime, timedelta

from app.news.dedupe import (
    NewsDeduplicator,
    clean_title_for_similarity,
    compute_char_ngrams,
    compute_title_similarity,
    jaccard_similarity,
    tokenize_title,
)
from app.news.models import NormalizedNewsItem


def make_norm_item(
    item_id: str,
    title: str,
    url: str | None = None,
    url_hash: str | None = None,
    published_at: datetime | None = None,
) -> NormalizedNewsItem:
    pub = published_at or datetime(2026, 11, 18, 10, 0, tzinfo=UTC)
    return NormalizedNewsItem(
        id=item_id,
        source="Test Source",
        title=title,
        cleaned_title=title,
        summary="Summary",
        content="Content",
        url=url,
        canonical_url=url,
        url_hash=url_hash or (f"hash_{item_id}" if url else None),
        title_hash=f"thash_{title.lower()}",
        published_at=pub,
        fetched_at=datetime.now(UTC),
        category="BUSINESS_NEWS",
    )


def test_clean_title_and_tokenize():
    title = "[BREAKING] ALERT: Reliance Industries Q2 profit surges 15% to Rs 19,000 crore!"
    cleaned = clean_title_for_similarity(title)
    assert not cleaned.startswith("breaking")
    assert not cleaned.startswith("alert")
    tokens = tokenize_title(title)
    assert "reliance" in tokens
    assert "industries" in tokens
    assert "profit" in tokens
    # Stop words must be filtered
    assert "to" not in tokens


def test_jaccard_and_ngram_similarity():
    s1 = {"reliance", "q2", "profit", "surges"}
    s2 = {"reliance", "q2", "net", "profit", "jumps"}
    sim = jaccard_similarity(s1, s2)
    assert 0.4 < sim < 0.7

    ngrams = compute_char_ngrams("reliance", n=3)
    assert "rel" in ngrams
    assert "eli" in ngrams


def test_compute_title_similarity_syndicated_headlines():
    t1 = "Reliance Industries Q2 net profit jumps 15% to Rs 19,000 crore"
    t2 = "Reliance Q2 profit surges 15% to Rs 19,000 cr on retail growth"
    sim = compute_title_similarity(t1, t2)
    assert sim >= 0.70


def test_compute_title_similarity_distinct_headlines():
    t1 = "TCS bags $450M multi-year digital transformation mandate in Europe"
    t2 = "Tata Steel inaugurates new blast furnace at Kalinganagar plant"
    sim = compute_title_similarity(t1, t2)
    assert sim < 0.30


def test_deduplicator_exact_url_hash():
    deduper = NewsDeduplicator()
    item1 = make_norm_item("news_1", "Title A", url="https://example.com/a", url_hash="hash_a")
    item2 = make_norm_item(
        "news_2", "Title B with different headline", url="https://example.com/a", url_hash="hash_a"
    )

    is_dup, dup_id, reason = deduper.check_duplicate(item2, [item1])
    assert is_dup is True
    assert dup_id == "news_1"
    assert reason == "exact_url"


def test_deduplicator_exact_title_hash():
    deduper = NewsDeduplicator()
    item1 = make_norm_item("news_1", "Identical Headline Here", url="https://example.com/1")
    item2 = make_norm_item("news_2", "Identical Headline Here", url="https://example.com/2")

    is_dup, dup_id, reason = deduper.check_duplicate(item2, [item1])
    assert is_dup is True
    assert dup_id == "news_1"
    assert reason == "exact_title"


def test_deduplicator_fuzzy_title_similarity():
    deduper = NewsDeduplicator(similarity_threshold=0.70)
    item1 = make_norm_item("news_1", "Infosys signs $450M cloud mandate with European tier-1 bank")
    item2 = make_norm_item(
        "news_2", "Infosys bags $450 million cloud transformation mandate with European bank"
    )

    is_dup, dup_id, reason = deduper.check_duplicate(item2, [item1])
    assert is_dup is True
    assert dup_id == "news_1"
    assert "title_similarity" in reason


def test_deduplicator_respects_time_window():
    deduper = NewsDeduplicator(window_hours=48)
    base_time = datetime(2026, 11, 10, 10, 0, tzinfo=UTC)
    old_time = base_time - timedelta(hours=60)

    item1 = make_norm_item("news_1", "Quarterly earnings preview", published_at=old_time)
    item2 = make_norm_item("news_2", "Quarterly earnings preview", published_at=base_time)

    # Separated by 60 hours (> 48 hour window): not deduplicated
    is_dup, dup_id, _ = deduper.check_duplicate(item2, [item1])
    assert is_dup is False
    assert dup_id is None
