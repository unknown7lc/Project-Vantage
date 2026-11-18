"""Tests for news relevance filter: macro financial terms, entity presence, and noise rejection."""

from app.news.filter import NewsRelevanceFilter
from app.news.models import EntityLinkResult


def test_filter_accepts_articles_with_linked_tickers():
    flt = NewsRelevanceFilter()
    entity_res = EntityLinkResult(primary_ticker="RELIANCE", tickers=["RELIANCE"])
    is_rel, reason = flt.is_relevant(
        title="Reliance acquires renewable solar module maker",
        text="Acquisition details announced to exchanges",
        entity_result=entity_res,
    )
    assert is_rel is True
    assert "linked_tickers" in reason


def test_filter_accepts_macro_financial_headlines_without_specific_company():
    flt = NewsRelevanceFilter()
    unlinked = EntityLinkResult(primary_ticker=None, tickers=[])

    macro_cases = [
        "RBI Monetary Policy Committee keeps repo rate unchanged at 6.5%",
        "Nifty hits fresh record high above 25,000 as FII buying resumes",
        "India headline CPI retail inflation eases to 4.8% in latest reading",
        "Union Budget pegs fiscal deficit at 4.9% for upcoming fiscal year",
        "Brent crude oil prices slide to $72 per barrel amid supply concerns",
        "SEBI tightens index derivatives position limits for prop trading desks",
        "Rupee trades in tight range against US dollar following FOMC statement",
    ]

    for headline in macro_cases:
        is_rel, reason = flt.is_relevant(title=headline, text=None, entity_result=unlinked)
        assert is_rel is True, f"Failed to mark macro headline as relevant: {headline}"
        assert "macro_keywords" in reason


def test_filter_rejects_noise_and_lifestyle():
    flt = NewsRelevanceFilter()
    unlinked = EntityLinkResult(primary_ticker=None, tickers=[])

    noise_cases = [
        "Daily horoscope for Aries and Taurus: what stars predict today",
        "IPL 2026 player auction preview: top cricket batsmen under the hammer",
        "Box office collection report: action movie crosses Rs 100 crore mark",
        "Five healthy Mediterranean dinner recipes to try this weekend",
    ]

    for headline in noise_cases:
        is_rel, reason = flt.is_relevant(title=headline, text=None, entity_result=unlinked)
        assert is_rel is False, f"Failed to filter noise headline: {headline}"
        assert reason in ("noise_keyword_detected", "unlinked_non_macro")


def test_filter_accepts_regulator_and_exchange_category_unconditionally():
    flt = NewsRelevanceFilter()
    unlinked = EntityLinkResult(primary_ticker=None, tickers=[])

    # SEBI circular mentioning cricket betting platforms must NOT be discarded
    is_rel, reason = flt.is_relevant(
        title="SEBI cautions investors against unregulated cricket betting and derivative tips",
        text="Market surveillance detected illicit schemes targeting retail accounts.",
        entity_result=unlinked,
        category="REGULATOR",
    )
    assert is_rel is True
    assert "official_category" in reason


def test_filter_rejects_very_short_headlines():
    flt = NewsRelevanceFilter()
    unlinked = EntityLinkResult(primary_ticker=None, tickers=[])
    is_rel, reason = flt.is_relevant(title="Breaking", text=None, entity_result=unlinked)
    assert is_rel is False
    assert reason == "title_too_short"
