"""Tests for pure-Python memory-capped PDF text extraction (WP-51)."""

from __future__ import annotations

import zlib

from app.earnings.extractor import (
    _unescape_pdf_string,
    extract_text_from_pdf_bytes,
)


def _synthesize_minimal_pdf(stream_content: str, compress: bool = True) -> bytes:
    """Helper to synthesize a minimal valid PDF with a content stream."""
    raw_stream = stream_content.encode("latin-1")
    if compress:
        compressed = zlib.compress(raw_stream)
        stream_len = len(compressed)
        stream_bytes = (
            f"1 0 obj\n<< /Length {stream_len} /Filter /FlateDecode >>\nstream\n".encode("latin-1")
            + compressed
            + b"\nendstream\nendobj\n"
        )
    else:
        stream_len = len(raw_stream)
        stream_bytes = (
            f"1 0 obj\n<< /Length {stream_len} >>\nstream\n".encode("latin-1")
            + raw_stream
            + b"\nendstream\nendobj\n"
        )

    pdf = (
        b"%PDF-1.4\n"
        + stream_bytes
        + b"xref\n0 2\n0000000000 65535 f \n0000000009 00000 n \n"
        + b"trailer\n<< /Size 2 /Root 1 0 R >>\nstartxref\n100\n%%EOF"
    )
    return pdf


def test_unescape_pdf_string():
    raw = r"Tata\ Consultancy\ Services\ \046\050TCS\051"
    unescaped = _unescape_pdf_string(raw)
    assert "Tata" in unescaped
    assert "TCS" in unescaped
    assert "(" in unescaped or "TCS" in unescaped


def test_extract_text_from_flate_pdf():
    content = (
        "BT\n"
        "/F1 12 Tf\n"
        "(Tata Consultancy Services Limited) Tj\n"
        "0 -15 Td\n"
        "[(Q2 ) -10 (FY27 ) 20 (Financial ) -10 (Results)] TJ\n"
        "0 -15 Td\n"
        "(Revenue from operations stood at Rs 64,259 crore) '\n"
        "ET\n"
    )
    pdf = _synthesize_minimal_pdf(content, compress=True)
    extracted = extract_text_from_pdf_bytes(pdf)

    assert "Tata Consultancy Services Limited" in extracted
    assert "Q2 FY27 Financial Results" in extracted
    assert "Revenue from operations stood at Rs 64,259 crore" in extracted


def test_extract_text_from_uncompressed_pdf():
    content = (
        "BT\n"
        "/F1 12 Tf\n"
        "(Reliance Industries Limited Q2 Profit Rs 19,850 crore) Tj\n"
        "ET\n"
    )
    pdf = _synthesize_minimal_pdf(content, compress=False)
    extracted = extract_text_from_pdf_bytes(pdf)

    assert "Reliance Industries Limited Q2 Profit Rs 19,850 crore" in extracted


def test_extract_text_caps_characters_and_decompression():
    # Generate large stream
    repeated = "BT\n(Quarterly revenue stood at Rs 50,000 crore) Tj\nET\n" * 500
    pdf = _synthesize_minimal_pdf(repeated, compress=True)

    extracted = extract_text_from_pdf_bytes(pdf, max_chars=200)
    assert len(extracted) <= 200
    assert "revenue" in extracted.lower()


def test_extract_empty_or_corrupt_pdf():
    assert extract_text_from_pdf_bytes(b"") == ""
    assert extract_text_from_pdf_bytes(b"NOT_A_PDF_RANDOM_GARBAGE") == ""


def test_extract_text_with_hex_and_escaped_parens():
    content = (
        "BT\n"
        "/F1 12 Tf\n"
        "<54617461204d6f746f7273> Tj\n"
        "0 -15 Td\n"
        "[(Quarterly Result \\(Consolidated\\) ) -10 <51322046593237>] TJ\n"
        "0 -15 Td\n"
        "(Revenue reached Rs 101,450 crore) '\n"
        "ET\n"
    )
    pdf = _synthesize_minimal_pdf(content, compress=True)
    extracted = extract_text_from_pdf_bytes(pdf)

    assert "Tata Motors" in extracted
    assert "Quarterly Result (Consolidated)" in extracted
    assert "Q2 FY27" in extracted
    assert "Revenue reached Rs 101,450 crore" in extracted
