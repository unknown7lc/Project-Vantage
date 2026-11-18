"""NIFTY 50 Sector Mapping and Sector Exposure Calculations (Gate RC-04)."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from decimal import Decimal

from app.paper.accounting import Position
from app.schemas import SectorExposure

# Canonical NIFTY 50 industry/sector classifications
NIFTY50_SECTOR_MAP: dict[str, str] = {
    "ADANIENT": "Metals & Mining",
    "ADANIPORTS": "Infrastructure",
    "APOLLOHOSP": "Healthcare & Pharma",
    "ASIANPAINT": "Consumer Goods",
    "AXISBANK": "Financials & Banking",
    "BSE": "Financials & Banking",
    "BAJAJ-AUTO": "Automotive",
    "BAJFINANCE": "Financials & Banking",
    "BAJAJFINSV": "Financials & Banking",
    "BEL": "Capital Goods & Defense",
    "BHARTIARTL": "Telecommunication",
    "CIPLA": "Healthcare & Pharma",
    "COALINDIA": "Energy / Oil & Gas",
    "DRREDDY": "Healthcare & Pharma",
    "EICHERMOT": "Automotive",
    "ETERNAL": "Consumer Goods",
    "GRASIM": "Construction Materials",
    "HCLTECH": "IT & Technology",
    "HDFCBANK": "Financials & Banking",
    "HDFCLIFE": "Financials & Banking",
    "HINDALCO": "Metals & Mining",
    "HINDUNILVR": "Consumer Goods",
    "ICICIBANK": "Financials & Banking",
    "ITC": "Consumer Goods",
    "INFY": "IT & Technology",
    "INDIGO": "Services & Aviation",
    "JSWSTEEL": "Metals & Mining",
    "JIOFIN": "Financials & Banking",
    "KOTAKBANK": "Financials & Banking",
    "LT": "Infrastructure",
    "M&M": "Automotive",
    "MARUTI": "Automotive",
    "MAXHEALTH": "Healthcare & Pharma",
    "NTPC": "Power & Utilities",
    "NESTLEIND": "Consumer Goods",
    "ONGC": "Energy / Oil & Gas",
    "POWERGRID": "Power & Utilities",
    "RELIANCE": "Energy / Oil & Gas",
    "SBILIFE": "Financials & Banking",
    "SHRIRAMFIN": "Financials & Banking",
    "SBIN": "Financials & Banking",
    "SUNPHARMA": "Healthcare & Pharma",
    "TCS": "IT & Technology",
    "TATACONSUM": "Consumer Goods",
    "TMPV": "Automotive",
    "TATASTEEL": "Metals & Mining",
    "TECHM": "IT & Technology",
    "TITAN": "Consumer Goods",
    "TRENT": "Consumer Goods",
    "ULTRACEMCO": "Construction Materials",
}


def get_symbol_sector(symbol: str, custom_map: Mapping[str, str] | None = None) -> str:
    """Return canonical sector name for symbol, falling back to custom_map or 'Diversified'."""
    sym = symbol.upper()
    if custom_map and sym in custom_map:
        return custom_map[sym]
    return NIFTY50_SECTOR_MAP.get(sym, "Diversified")


def calculate_sector_exposures(
    positions: Sequence[Position],
    equity_paise: int,
    limit_pct: float = 30.0,
    marks: Mapping[str, Decimal] | None = None,
    custom_sector_map: Mapping[str, str] | None = None,
) -> list[SectorExposure]:
    """Calculate aggregate sector exposure percentages and values matching OpenAPI schema."""
    sector_values: dict[str, int] = defaultdict(int)
    total_positions_val = 0

    for pos in positions:
        mark = marks.get(pos.symbol, pos.entry_price) if marks else pos.entry_price
        val = int(mark * pos.quantity * 100)
        sector = get_symbol_sector(pos.symbol, custom_sector_map)
        sector_values[sector] += val
        total_positions_val += val

    exposures: list[SectorExposure] = []
    eq_float = float(equity_paise) if equity_paise > 0 else 1.0

    # Include key sectors that have positions
    for sector, val_paise in sorted(sector_values.items()):
        pct = round((val_paise / eq_float) * 100, 2)
        exposures.append(
            SectorExposure(
                sector=sector,
                exposure_pct=pct,
                limit_pct=limit_pct,
                value_paise=val_paise,
            )
        )

    # Cash & Free Margin row
    cash_val = max(0, equity_paise - total_positions_val)
    cash_pct = round((cash_val / eq_float) * 100, 2)
    exposures.append(
        SectorExposure(
            sector="Cash & Free Margin",
            exposure_pct=cash_pct,
            limit_pct=100.0,
            value_paise=cash_val,
        )
    )

    return exposures
