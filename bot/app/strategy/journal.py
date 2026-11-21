"""Decision Journal record creation and reasoning text formatting."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any


@dataclass(frozen=True, slots=True)
class DecisionRecord:
    """An autonomous trade decision record to be persisted in decision_journal."""

    id: str
    symbol: str
    strategy: str
    action: str  # ENTER_LONG | EXIT_SQUAREOFF | SKIP_ENTRY
    risk_gate_result: str  # PASSED | BLOCKED
    confidence_score: Decimal
    llm_reasoning: str
    ts: datetime


def generate_decision_id(
    ts: datetime,
    symbol: str,
    profile_id: str = "",
    seq: int = 1,
) -> str:
    """Deterministic, unique ID for a decision journal entry."""
    epoch_sec = int(ts.timestamp())
    sym_slug = symbol.replace(" ", "").replace("-", "").upper()[:6]
    prof_slug = f"_{profile_id[:4]}" if profile_id else ""
    return f"dec_{epoch_sec:x}{prof_slug}_{sym_slug}_{seq:02d}"


def format_reasoning(
    *,
    reasons: Sequence[str],
    confidence: float,
    risk_checks: Sequence[tuple[str, str, bool]],
    verdict: str,
    raw_confidence: float | None = None,
    fusion_reasons: Sequence[str] | None = None,
    confirming_news: Sequence[Any] | None = None,
    conflicting_news: Sequence[Any] | None = None,
    confirming_families: Sequence[str] | None = None,
) -> str:
    """Format structured technical and sentiment rationale matching Decision Journal contract."""
    sections: list[str] = ["[STEP 1 · TECHNICAL SIGNAL EVALUATION]"]
    for r in reasons:
        sections.append(f"• {r}")

    sections.append("\n[STEP 2 · AI NEWS & SENTIMENT FUSION (M5/M6)]")
    if confirming_families:
        families_str = ", ".join(confirming_families)
        sections.append(f"• Independent confirming signal families: {families_str}.")

    if confirming_news:
        for item in confirming_news:
            headline = getattr(item, "headline", "") or "Indian financial news report"
            score = float(getattr(item, "sentiment_score", 0.0))
            mat = getattr(item, "materiality", "MEDIUM")
            event_type = getattr(item, "event_type", "MACRO")
            sections.append(
                f"• News [{mat} materiality, {event_type}]: \"{headline}\" "
                f"(sentiment score: {score:+.2f})."
            )
    if conflicting_news:
        for item in conflicting_news:
            headline = getattr(item, "headline", "") or "Adverse market report"
            score = float(getattr(item, "sentiment_score", 0.0))
            mat = getattr(item, "materiality", "HIGH")
            sections.append(
                f"• Conflicting news [{mat} materiality]: \"{headline}\" "
                f"(sentiment score: {score:+.2f})."
            )
    if not confirming_news and not conflicting_news:
        if fusion_reasons:
            for fr in fusion_reasons:
                sections.append(f"• {fr}")
        else:
            sections.append("• Standalone technical trigger; no recent news in window.")

    raw_val = raw_confidence if raw_confidence is not None else confidence
    if abs(raw_val - confidence) > 0.001:
        diff = confidence - raw_val
        sign = "+" if diff > 0 else ""
        sections.append(
            f"• Raw conviction: {raw_val:.2f} → composite confidence: {confidence:.2f} "
            f"({sign}{diff:.2f} news sentiment adjustment)."
        )
    else:
        sections.append(
            f"• Raw conviction: {raw_val:.2f} → composite confidence: {confidence:.2f}."
        )

    sections.append("\n[STEP 3 · M8 AUTONOMOUS RISK GATE AUDIT]")
    for code, detail, passed in risk_checks:
        tag = "[PASS]" if passed else "[BLOCKED]"
        sections.append(f"• {code}: {detail} {tag}")

    sections.append(f"• Verdict: {verdict}")
    return "\n".join(sections)
