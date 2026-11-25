"""Pure-Python Post-Announcement Earnings Drift (PEAD) signal engine (WP-52).

Evaluates extracted quarterly financial statements (WP-51) and corporate earnings
events (WP-50) to produce normalized earnings surprise scores, drift eligibility
windows, and post-announcement blackout/veto signals.

Zero SQLAlchemy, FastAPI, network, or wall-clock dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from app.earnings.models import EarningsEvent, EarningsReport, HeadlineSurprise


@dataclass(frozen=True, slots=True)
class EarningsSignalSnapshot:
    """Normalized post-announcement earnings surprise & drift signal."""

    symbol: str
    fiscal_quarter: str
    report_date: date
    headline_surprise: str  # POSITIVE | NEUTRAL | NEGATIVE
    surprise_score: float  # -1.0 to +1.0
    yoy_revenue_growth_pct: float
    yoy_pat_growth_pct: float
    ebitda_margin_pct: float
    eps_surprise_pct: float | None
    direction: str  # BULLISH | BEARISH | NEUTRAL
    drift_eligible: bool
    age_days: int
    guidance_summary: str | None = None
    one_offs: tuple[str, ...] = ()
    rationale: str = ""

    def to_dict(self) -> dict[str, object]:
        """Serialize to dictionary matching EarningsDriftSignalResponse."""
        return {
            "symbol": self.symbol,
            "fiscal_quarter": self.fiscal_quarter,
            "report_date": self.report_date.isoformat(),
            "headline_surprise": self.headline_surprise,
            "surprise_score": self.surprise_score,
            "yoy_revenue_growth_pct": self.yoy_revenue_growth_pct,
            "yoy_pat_growth_pct": self.yoy_pat_growth_pct,
            "ebitda_margin_pct": self.ebitda_margin_pct,
            "eps_surprise_pct": self.eps_surprise_pct,
            "direction": self.direction,
            "drift_eligible": self.drift_eligible,
            "age_days": self.age_days,
            "guidance_summary": self.guidance_summary,
            "one_offs": list(self.one_offs),
            "rationale": self.rationale,
        }


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, val))


def evaluate_earnings_surprise(
    report: EarningsReport | None,
    event: EarningsEvent | None,
    as_of: date,
    *,
    drift_window_days: int = 5,
    min_pat_growth_pct: float = 10.0,
    min_rev_growth_pct: float = 0.0,
    min_surprise_score: float = 0.25,
) -> EarningsSignalSnapshot | None:
    """Compute a normalized post-announcement earnings surprise signal as of `as_of`.

    Returns None if neither a report nor an announced event is available, or if
    the report/announcement date is in the future relative to `as_of`.
    """
    if report is None and event is None:
        return None

    symbol = (report.symbol if report is not None else event.symbol).upper()  # type: ignore[union-attr]
    fiscal_quarter = (
        report.fiscal_quarter if report is not None else event.fiscal_quarter  # type: ignore[union-attr]
    )
    report_date = (
        report.report_date if report is not None else event.announcement_date  # type: ignore[union-attr]
    )

    age_days = (as_of - report_date).days
    if age_days < 0:
        return None

    eps_surprise_pct = (
        float(event.surprise_pct)
        if event is not None and event.surprise_pct is not None
        else None
    )

    if report is not None:
        headline = report.headline_surprise.upper()
        yoy_rev = float(report.yoy_revenue_growth_pct)
        yoy_pat = float(report.yoy_pat_growth_pct)
        ebitda_margin = float(report.ebitda_margin_pct)
        guidance = report.guidance_summary
        one_offs = tuple(report.one_offs)
    else:
        # Event-only fallback (when consensus surprise_pct is present without full report)
        yoy_rev = 0.0
        yoy_pat = 0.0
        ebitda_margin = 0.0
        guidance = event.llm_summary if event is not None else None
        one_offs = ()
        if eps_surprise_pct is not None and eps_surprise_pct >= 5.0:
            headline = HeadlineSurprise.POSITIVE.value
        elif eps_surprise_pct is not None and eps_surprise_pct <= -5.0:
            headline = HeadlineSurprise.NEGATIVE.value
        else:
            headline = HeadlineSurprise.NEUTRAL.value

    # Composite surprise score in [-1.0, 1.0]
    headline_base = 0.0
    if headline == HeadlineSurprise.POSITIVE.value:
        headline_base = 0.40
    elif headline == HeadlineSurprise.NEGATIVE.value:
        headline_base = -0.40

    pat_component = _clamp(yoy_pat / 50.0, -1.0, 1.0) * 0.35
    rev_component = _clamp(yoy_rev / 40.0, -1.0, 1.0) * 0.20
    eps_component = (
        _clamp(eps_surprise_pct / 20.0, -1.0, 1.0) * 0.25
        if eps_surprise_pct is not None
        else 0.0
    )

    raw_score = headline_base + pat_component + rev_component + eps_component

    # Earnings quality discount: one-off gains should not inflate bullish PEAD conviction
    if one_offs and raw_score > 0:
        raw_score = max(0.0, raw_score - 0.15)

    surprise_score = round(_clamp(raw_score, -1.0, 1.0), 3)

    if surprise_score >= min_surprise_score and headline != HeadlineSurprise.NEGATIVE.value:
        direction = "BULLISH"
    elif surprise_score <= -min_surprise_score or headline == HeadlineSurprise.NEGATIVE.value:
        direction = "BEARISH"
    else:
        direction = "NEUTRAL"

    in_window = 0 <= age_days <= max(0, drift_window_days)
    meets_fundamentals = (
        yoy_pat >= min_pat_growth_pct and yoy_rev >= min_rev_growth_pct
    ) or (eps_surprise_pct is not None and eps_surprise_pct >= 5.0)

    drift_eligible = bool(
        in_window and direction == "BULLISH" and meets_fundamentals
    )

    parts = [
        f"{fiscal_quarter} ({report_date.isoformat()}, T+{age_days}d)",
        f"headline={headline}",
        f"PAT YoY={yoy_pat:+.1f}%",
        f"Rev YoY={yoy_rev:+.1f}%",
    ]
    if eps_surprise_pct is not None:
        parts.append(f"EPS surprise={eps_surprise_pct:+.1f}%")
    if one_offs:
        parts.append(f"one-offs={len(one_offs)}")
    parts.append(f"score={surprise_score:+.2f}")
    rationale = "; ".join(parts)

    return EarningsSignalSnapshot(
        symbol=symbol,
        fiscal_quarter=fiscal_quarter,
        report_date=report_date,
        headline_surprise=headline,
        surprise_score=surprise_score,
        yoy_revenue_growth_pct=round(yoy_rev, 2),
        yoy_pat_growth_pct=round(yoy_pat, 2),
        ebitda_margin_pct=round(ebitda_margin, 2),
        eps_surprise_pct=round(eps_surprise_pct, 2) if eps_surprise_pct is not None else None,
        direction=direction,
        drift_eligible=drift_eligible,
        age_days=age_days,
        guidance_summary=guidance,
        one_offs=one_offs,
        rationale=rationale,
    )
