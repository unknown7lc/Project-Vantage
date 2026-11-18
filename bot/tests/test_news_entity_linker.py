"""Tests for NIFTY 50 entity linking, alias dictionary, disambiguation and false positive checks."""

import pytest

from app.news.entity_linker import (
    NIFTY50_ALIASES,
    NewsEntityLinker,
    verify_all_nifty50_covered,
)
from app.universe import NIFTY50


def test_verify_all_50_nifty50_symbols_covered():
    assert verify_all_nifty50_covered() is True
    assert len(NIFTY50) == 50
    for sym in NIFTY50:
        assert sym in NIFTY50_ALIASES or sym in {
            "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK",
            "BAJAJ-AUTO", "BAJFINANCE", "BAJAJFINSV", "BEL", "BHARTIARTL",
            "BSE", "CIPLA", "COALINDIA", "DRREDDY", "EICHERMOT", "ETERNAL",
            "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HINDALCO", "HINDUNILVR",
            "ICICIBANK", "INDIGO", "INFY", "ITC", "JIOFIN", "JSWSTEEL", "KOTAKBANK",
            "LT", "M&M", "MARUTI", "MAXHEALTH", "NESTLEIND", "NTPC", "ONGC",
            "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN", "SUNPHARMA",
            "TATACONSUM", "TATASTEEL", "TCS", "TECHM", "TITAN", "TMPV", "TRENT",
            "ULTRACEMCO",
        }


@pytest.mark.parametrize(
    ("headline", "expected_ticker"),
    [
        ("Reliance Industries reports 14% jump in Jamnagar gross refining margins", "RELIANCE"),
        ("RIL board approves 1:1 bonus issue at annual general meeting", "RELIANCE"),
        ("Mukesh Ambani outlines 5G rollout and retail expansion strategy", "RELIANCE"),
        ("Jio Platforms adds 4 million net wireless subscribers in October", "RELIANCE"),
        ("TCS bags ₹2,900 Cr core banking modernization extension from US consortium", "TCS"),
        ("Tata Consultancy Services appoints new chief technology officer", "TCS"),
        ("Infosys signs multi-year $450M cloud transformation deal with European bank", "INFY"),
        ("Salil Parekh reaffirms constant currency revenue guidance at 4-5%", "INFY"),
        ("HDFC Bank Q2 net profit rises 16% as retail loan book expands", "HDFCBANK"),
        ("State Bank of India reports record net interest margin in Q2", "SBIN"),
        ("Dinesh Khara comments on corporate credit growth and asset quality", "SBIN"),
        ("Zomato parent Eternal reports surge in Blinkit gross order value", "ETERNAL"),
        ("Deepinder Goyal unveils new dark store logistics expansion", "ETERNAL"),
        ("Tata Motors passenger vehicle division records 8% growth in EV sales", "TMPV"),
        ("Jaguar Land Rover wholesale volumes up 29% YoY in global markets", "TMPV"),
        ("Royal Enfield sales touch monthly record on festive demand", "EICHERMOT"),
        ("Larsen & Toubro wins mega offshore order from Middle East energy giant", "LT"),
        ("L&T construction division bags major high-speed rail corridor package", "LT"),
        ("Sun Pharma gets US FDA approval for generic dermatology formulation", "SUNPHARMA"),
        ("Maruti Suzuki achieves milestone of 30 million cumulative car production", "MARUTI"),
        ("ITC Ltd cigarette and FMCG segments show steady volume growth", "ITC"),
        ("Bharti Airtel completes 5G deployment across 5,000 cities in India", "BHARTIARTL"),
    ],
)
def test_entity_linker_prominent_symbols(headline: str, expected_ticker: str):
    linker = NewsEntityLinker()
    res = linker.link(headline)
    assert expected_ticker in res.tickers
    assert res.primary_ticker == expected_ticker


def test_entity_linker_disambiguation_tata_companies():
    linker = NewsEntityLinker()

    # Tata Steel should match TATASTEEL only, not TMPV or TATACONSUM
    res_steel = linker.link("Tata Steel inaugurates new electric arc furnace at Ludhiana")
    assert res_steel.primary_ticker == "TATASTEEL"
    assert "TMPV" not in res_steel.tickers
    assert "TATACONSUM" not in res_steel.tickers

    # Tata Consumer should match TATACONSUM only
    res_consum = linker.link("Tata Consumer Products acquires organic tea and spice brand")
    assert res_consum.primary_ticker == "TATACONSUM"
    assert "TATASTEEL" not in res_consum.tickers
    assert "TMPV" not in res_consum.tickers

    # Tata Motors should match TMPV only
    res_motors = linker.link("Tata Motors expands electric bus fleet delivery in Delhi")
    assert res_motors.primary_ticker == "TMPV"
    assert "TATASTEEL" not in res_motors.tickers


def test_entity_linker_disambiguation_bajaj_companies():
    linker = NewsEntityLinker()

    res_auto = linker.link("Bajaj Auto launches new Chetak electric scooter variant")
    assert res_auto.primary_ticker == "BAJAJ-AUTO"
    assert "BAJFINANCE" not in res_auto.tickers

    res_fin = linker.link("Bajaj Finance raises deposit rates across 2-year tenures")
    assert res_fin.primary_ticker == "BAJFINANCE"
    assert "BAJAJ-AUTO" not in res_fin.tickers


def test_entity_linker_disambiguation_hdfc_and_sbi():
    linker = NewsEntityLinker()

    res_life = linker.link("HDFC Life reports 15% growth in value of new business")
    assert res_life.primary_ticker == "HDFCLIFE"

    res_sbilife = linker.link("SBI Life Insurance individual APE surges in festive season")
    assert res_sbilife.primary_ticker == "SBILIFE"


def test_entity_linker_false_positive_prevention():
    linker = NewsEntityLinker()

    # Common English words ('it', 'be', 'on', 'at', 'lt') should NOT trigger tickers
    text_it = "The board said it will review capital expenditure next quarter."
    res_it = linker.link(text_it)
    assert "ITC" not in res_it.tickers

    text_be = "Production will be suspended during the scheduled annual plant shutdown."
    res_be = linker.link(text_be)
    assert "BEL" not in res_be.tickers

    text_on = "Refinery operations were on schedule during the maintenance turnaround."
    res_on = linker.link(text_on)
    assert "ONGC" not in res_on.tickers

    text_lt = "The lieutenant general inspected border infrastructure projects."
    res_lt = linker.link(text_lt)
    assert "LT" not in res_lt.tickers

    # LT military/governmental titles should NOT link to Larsen & Toubro
    res_lt_gov = linker.link("LT GOVERNOR VK SAXENA CLEARS LAND ACQUISITION IN DELHI")
    assert "LT" not in res_lt_gov.tickers
    res_lt_gen = linker.link("LT Gen Manoj Pande addresses annual army commanders conference")
    assert "LT" not in res_lt_gen.tickers

    # General market exchange mentions should NOT link to stock BSE Limited
    res_bse_sensex = linker.link("Nifty, BSE Sensex settle flat after volatile trading session")
    assert "BSE" not in res_bse_sensex.tickers
    res_bse_fii = linker.link("FIIs sell shares worth Rs 2,500 crore on BSE and NSE today")
    assert "BSE" not in res_bse_fii.tickers

    # Legitimate corporate news for BSE Limited and L&T should match
    res_bse_co = linker.link("BSE Limited reports record quarterly net profit")
    assert res_bse_co.primary_ticker == "BSE"
    res_bse_shares = linker.link("BSE shares surge 8% following transaction fee revision")
    assert res_bse_shares.primary_ticker == "BSE"

    res_lt_co = linker.link("L&T secures Rs 4,500 crore offshore power grid order")
    assert res_lt_co.primary_ticker == "LT"
    res_lt_direct = linker.link("LT reports 18% jump in consolidated quarterly profit")
    assert res_lt_direct.primary_ticker == "LT"


def test_entity_linker_primary_ticker_precedence():
    linker = NewsEntityLinker()

    # Headline mentions TCS, body mentions Infosys and Wipro
    headline = "TCS announces strategic AI cloud partnership"
    body = "While Infosys and other peers noted cautious enterprise discretionary IT spending..."
    res = linker.link(headline, body)
    assert res.primary_ticker == "TCS"
    assert "INFY" in res.tickers

    # First appearing company in headline takes primary precedence regardless of rule length
    res_steel_first = linker.link("Tata Steel and Tata Motors report quarterly earnings")
    assert res_steel_first.primary_ticker == "TATASTEEL"
    assert "TMPV" in res_steel_first.tickers

    res_motors_first = linker.link("Tata Motors and Tata Consumer report quarterly earnings")
    assert res_motors_first.primary_ticker == "TMPV"
    assert "TATACONSUM" in res_motors_first.tickers
