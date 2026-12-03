"""Tests for corporate earnings reports and extraction API endpoints (WP-51)."""

from __future__ import annotations

import base64


def test_get_earnings_reports_autoseeds(client, session):
    resp = client.get("/api/v1/earnings/reports")
    assert resp.status_code == 200
    reports = resp.json()
    assert len(reports) >= 5

    sample = reports[0]
    required_keys = [
        "id",
        "symbol",
        "fiscal_quarter",
        "report_date",
        "revenue_cr",
        "ebitda_cr",
        "pat_cr",
        "ebitda_margin_pct",
        "yoy_revenue_growth_pct",
        "yoy_pat_growth_pct",
        "headline_surprise",
    ]
    for k in required_keys:
        assert k in sample, f"Missing required OpenAPI key: {k}"


def test_get_earnings_reports_filter_by_symbol(client, session):
    resp = client.get("/api/v1/earnings/reports?symbol=SBIN")
    assert resp.status_code == 200
    reports = resp.json()
    assert len(reports) >= 1
    assert reports[0]["symbol"] == "SBIN"
    assert reports[0]["revenue_cr"] == 112450.00


def test_get_earnings_reports_by_symbol_path(client, session):
    resp = client.get("/api/v1/earnings/reports/BHARTIARTL")
    assert resp.status_code == 200
    reports = resp.json()
    assert len(reports) >= 1
    assert reports[0]["symbol"] == "BHARTIARTL"
    assert reports[0]["ebitda_margin_pct"] == 52.83


def test_extract_earnings_report_from_text(client, session, admin):
    payload = {
        "ticker": "TCS",
        "quarter": "Q2 FY27",
        "text": (
            "Tata Consultancy Services Q2 FY27 Results: "
            "Revenue from operations was Rs 64,259 crore, up 7.6% YoY. "
            "Operating profit EBITDA stood at Rs 16,707 crore (margin 26.0%). "
            "Net profit PAT rose 5.0% YoY to Rs 11,909 crore. EPS was Rs 32.80."
        ),
        "use_llm": False,
        "save": True,
    }
    resp = client.post("/api/v1/earnings/extract", headers=admin, json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["report"]["symbol"] == "TCS"
    assert data["report"]["revenue_cr"] == 64259.00
    assert data["report"]["pat_cr"] == 11909.00
    assert data["report"]["eps"] == 32.80
    assert data["fallback_used"] is True or data["extraction_model"] == "heuristic-regex"


def test_extract_earnings_report_from_base64_pdf(client, session, admin):
    import zlib
    stream = b"BT\n(HCL Technologies Q2 revenue Rs 28,862 crore, PAT Rs 4,235 crore) Tj\nET\n"
    compressed = zlib.compress(stream)
    pdf_bytes = (
        b"%PDF-1.4\n1 0 obj\n<< /Length "
        + str(len(compressed)).encode("latin-1")
        + b" /Filter /FlateDecode >>\nstream\n"
        + compressed
        + b"\nendstream\nendobj\ntrailer\n<< /Root 1 0 R >>\n%%EOF"
    )
    b64_pdf = base64.b64encode(pdf_bytes).decode("ascii")

    payload = {
        "ticker": "HCLTECH",
        "quarter": "Q2 FY27",
        "pdf_base64": b64_pdf,
        "use_llm": False,
        "save": False,
    }
    resp = client.post("/api/v1/earnings/extract", headers=admin, json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["report"]["symbol"] == "HCLTECH"
    assert data["report"]["revenue_cr"] == 28862.00
    assert data["report"]["pat_cr"] == 4235.00


def test_extract_earnings_report_missing_content(client, session, admin):
    payload = {"ticker": "TCS"}
    resp = client.post("/api/v1/earnings/extract", headers=admin, json=payload)
    assert resp.status_code == 400
    assert "Must provide at least one" in resp.json()["detail"]
