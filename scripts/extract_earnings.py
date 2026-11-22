"""WP-51: Operational CLI for quarterly corporate report forensic extraction.

Extracts structured quarterly financial reports (revenue, EBITDA, PAT, margins, YoY/QoQ,
guidance, one-offs, headline surprise) from exchange disclosures, raw text, stream-capped PDF
files, and standardized MCA/SEBI Ind-AS XBRL/XML filings.

Usage examples:
    python scripts/extract_earnings.py --ticker TCS --text "TCS Q2 revenue Rs 64,259 cr..."
    python scripts/extract_earnings.py --ticker INFY --file data/infy_q2.pdf --save
    python scripts/extract_earnings.py --ticker RELIANCE --file data/ril_xbrl.xml --save
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys

# Ensure bot/ and repo root are in sys.path
_HERE = Path(__file__).resolve().parent
_REPO_ROOT = _HERE.parent
_BOT_DIR = _REPO_ROOT / "bot"
for _p in (str(_BOT_DIR), str(_REPO_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from app.db import get_sessionmaker  # noqa: E402
from app.earnings.extractor import EarningsReportExtractor  # noqa: E402
from app.llm.gateway import LLMGateway  # noqa: E402
from app.settings import get_settings  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("extract_earnings")


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract corporate quarterly financial statements.")
    parser.add_argument("--ticker", required=True, type=str, help="NSE ticker symbol, e.g. TCS")
    parser.add_argument("--quarter", type=str, default=None, help="Fiscal quarter, e.g. 'Q2 FY27'")
    parser.add_argument("--text", type=str, default=None, help="Raw text of earnings announcement")
    parser.add_argument("--file", type=str, default=None, help="Path to PDF, XML/XBRL, or text file")
    parser.add_argument("--no-llm", action="store_true", help="Force deterministic heuristic extraction without LLM")
    parser.add_argument("--save", action="store_true", help="Persist extracted report into database and sync calendar")
    args = parser.parse_args()

    content: str | bytes = ""
    source_type = "TEXT"

    if args.file:
        file_path = Path(args.file)
        if not file_path.exists():
            log.error("File not found: %s", args.file)
            sys.exit(1)

        suffix = file_path.suffix.lower()
        if suffix == ".pdf":
            content = file_path.read_bytes()
            source_type = "PDF"
        elif suffix in (".xml", ".xbrl"):
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            source_type = "XBRL"
        else:
            content = file_path.read_text(encoding="utf-8", errors="ignore")
            source_type = "TEXT"
    elif args.text:
        content = args.text
        source_type = "TEXT"
    else:
        log.error("Must supply either --text or --file")
        sys.exit(1)

    SessionLocal = get_sessionmaker() if args.save else None
    session = SessionLocal() if SessionLocal else None

    try:
        extractor = EarningsReportExtractor(gateway=LLMGateway(settings=get_settings()))
        report, meta = extractor.extract(
            content=content,
            ticker=args.ticker,
            quarter=args.quarter,
            source_type=source_type,
            session=session,
            use_llm=not args.no_llm,
            save=args.save,
        )

        print(json.dumps(report.to_dict(), indent=2))
        log.info(
            "Extraction completed for %s %s in %.1fms (model: %s, blackout lifted: %s)",
            report.symbol,
            report.fiscal_quarter,
            meta.get("elapsed_ms", 0.0),
            meta.get("extraction_model", "unknown"),
            meta.get("blackout_lifted", False),
        )
    finally:
        if session:
            session.close()


if __name__ == "__main__":
    main()
