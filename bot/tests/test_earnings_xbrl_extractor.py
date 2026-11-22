"""Tests for MCA / SEBI Ind-AS XBRL/XML financial report extraction (WP-51)."""

from __future__ import annotations

from app.earnings.extractor import extract_financials_from_xbrl


def test_extract_xbrl_standard_mca_taxonomy():
    xbrl_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrl xmlns:in-bse-fin="http://www.bseindia.com/xbrl/fin/2020-03-31/in-bse-fin">
        <in-bse-fin:Symbol>INFY</in-bse-fin:Symbol>
        <in-bse-fin:FiscalQuarter>Q2 FY27</in-bse-fin:FiscalQuarter>
        <in-bse-fin:RevenueFromOperations unitRef="Cr">40986.00</in-bse-fin:RevenueFromOperations>
        <in-bse-fin:EBITDA unitRef="Cr">8648.00</in-bse-fin:EBITDA>
        <in-bse-fin:ProfitLossAfterTax unitRef="Cr">6506.00</in-bse-fin:ProfitLossAfterTax>
        <in-bse-fin:BasicEarningsLossPerShare>15.70</in-bse-fin:BasicEarningsLossPerShare>
        <in-bse-fin:YoYRevenueGrowthPct>5.10</in-bse-fin:YoYRevenueGrowthPct>
        <in-bse-fin:YoYPatGrowthPct>4.70</in-bse-fin:YoYPatGrowthPct>
    </xbrl>
    """
    res = extract_financials_from_xbrl(xbrl_xml)
    assert res is not None
    assert res.ticker == "INFY"
    assert res.period == "Q2 FY27"
    assert res.revenue_cr == 40986.00
    assert res.ebitda_cr == 8648.00
    assert res.pat_cr == 6506.00
    assert res.eps == 15.70
    assert res.yoy_revenue_growth_pct == 5.10
    assert res.yoy_pat_growth_pct == 4.70


def test_extract_xbrl_unit_scale_conversion():
    # Value in Lakhs: 1,000,000 Lakhs = 10,000 Crores
    xbrl_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrli:xbrl xmlns:xbrli="http://www.xbrl.org/2003/instance">
        <Symbol>TCS</Symbol>
        <FiscalQuarter>Q2 FY27</FiscalQuarter>
        <RevenueFromOperations unitRef="INR_Lakhs">6425900.00</RevenueFromOperations>
        <ProfitLossAfterTax unitRef="INR_Lakhs">1190900.00</ProfitLossAfterTax>
        <BasicEarningsLossPerShare>32.80</BasicEarningsLossPerShare>
    </xbrli:xbrl>
    """
    res = extract_financials_from_xbrl(xbrl_xml)
    assert res is not None
    assert res.ticker == "TCS"
    assert res.revenue_cr == 64259.00
    assert res.pat_cr == 11909.00
    assert res.eps == 32.80


def test_extract_invalid_or_non_xbrl():
    assert extract_financials_from_xbrl("<root><empty>value</empty></root>") is None
    assert extract_financials_from_xbrl("NOT_XML") is None


def test_extract_xbrl_unit_ref_inr_with_scale_crores():
    # SEBI/BSE filings with unitRef="INR" and scale="Crores" or scale="7"
    xbrl_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrl>
        <Symbol>RELIANCE</Symbol>
        <FiscalQuarter>Q2 FY27</FiscalQuarter>
        <RevenueFromOperations unitRef="INR" scale="Crores">235481.00</RevenueFromOperations>
        <ProfitLossAfterTax unitRef="INR" scale="Crores">19850.00</ProfitLossAfterTax>
        <BasicEarningsLossPerShare>29.36</BasicEarningsLossPerShare>
    </xbrl>
    """
    res = extract_financials_from_xbrl(xbrl_xml)
    assert res is not None
    assert res.ticker == "RELIANCE"
    assert res.revenue_cr == 235481.00
    assert res.pat_cr == 19850.00
    assert res.eps == 29.36


def test_extract_xbrl_raw_rupees_scale():
    # Raw rupee value in XBRL without scale attribute (>= 1e7)
    xbrl_xml = """<?xml version="1.0" encoding="UTF-8"?>
    <xbrl>
        <Symbol>INFY</Symbol>
        <FiscalQuarter>Q2 FY27</FiscalQuarter>
        <RevenueFromOperations unitRef="INR">409860000000.00</RevenueFromOperations>
        <ProfitLossAfterTax unitRef="INR">65060000000.00</ProfitLossAfterTax>
        <BasicEarningsLossPerShare>15.70</BasicEarningsLossPerShare>
    </xbrl>
    """
    res = extract_financials_from_xbrl(xbrl_xml)
    assert res is not None
    assert res.ticker == "INFY"
    assert res.revenue_cr == 40986.00
    assert res.pat_cr == 6506.00
    assert res.eps == 15.70
