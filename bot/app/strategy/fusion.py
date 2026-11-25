"""Signal Fusion Engine v2 (WP-43 / Master Plan Section 6 M4).

Combines deterministic technical strategies (momentum, mean reversion, volume flow) with
LLM-scored financial news sentiment. Enforces multi-family agreement, adverse news vetoes,
and composite confidence calibration without any external I/O or wall-clock dependencies.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from app.earnings.signal import EarningsSignalSnapshot
from app.paper.common import Side
from app.risk.models import NewsScoreItem
from app.strategy.base import SignalCandidate


def _normalize_dt(dt: datetime) -> datetime:
    """Normalize datetime to UTC-aware datetime to prevent TypeError on subtraction."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt


class SignalFamily(StrEnum):
    """Independent signal families for multi-family agreement (Section 6 M4)."""

    PRICE_MOMENTUM = "PRICE_MOMENTUM"
    VOLUME_FLOW = "VOLUME_FLOW"
    MEAN_REVERSION = "MEAN_REVERSION"
    NEWS_SENTIMENT = "NEWS_SENTIMENT"
    EARNINGS_SURPRISE = "EARNINGS_SURPRISE"


@dataclass(frozen=True, slots=True)
class FusionResult:
    """Outcome of Signal Fusion v2 evaluation on a trade candidate."""

    candidate: SignalCandidate
    passed: bool
    raw_confidence: float
    composite_confidence: float
    confirming_families: tuple[str, ...]
    confirming_news: tuple[NewsScoreItem, ...]
    conflicting_news: tuple[NewsScoreItem, ...]
    fusion_reasons: tuple[str, ...]
    rejection_reason: str | None = None
    fused_candidate: SignalCandidate | None = None
    earnings_signal: EarningsSignalSnapshot | None = None


def _get_technical_families(candidate: SignalCandidate) -> list[str]:
    """Derive underlying technical confirmation families from strategy candidate."""
    strat = candidate.strategy.lower()
    families: list[str] = []
    if "earnings_drift" in strat:
        families.append(SignalFamily.EARNINGS_SURPRISE.value)
        families.append(SignalFamily.PRICE_MOMENTUM.value)
        if any("volume" in r.lower() for r in candidate.reasons):
            families.append(SignalFamily.VOLUME_FLOW.value)
    elif "breakout" in strat or "trend" in strat:
        # Trend breakout fuses Price Action Momentum with Volume Surge confirmation
        families.append(SignalFamily.PRICE_MOMENTUM.value)
        families.append(SignalFamily.VOLUME_FLOW.value)
    elif "reversion" in strat or "rsi" in strat:
        # Mean reversion fuses Statistical Reversion (RSI) with Reversal Price Action
        families.append(SignalFamily.MEAN_REVERSION.value)
        families.append(SignalFamily.PRICE_MOMENTUM.value)
    else:
        families.append(SignalFamily.PRICE_MOMENTUM.value)
        if any("volume" in r.lower() for r in candidate.reasons):
            families.append(SignalFamily.VOLUME_FLOW.value)
    return families


def _materiality_multiplier(materiality: str, score: float) -> float:
    mat = materiality.upper()
    if mat == "HIGH" or score >= 0.70:
        return 1.0
    if mat == "MEDIUM" or score >= 0.40:
        return 0.75
    return 0.40


def _lookup_earnings_signal(
    symbol: str,
    earnings_signals: Mapping[str, EarningsSignalSnapshot] | None,
) -> EarningsSignalSnapshot | None:
    if not earnings_signals:
        return None
    sym = symbol.upper()
    sig = earnings_signals.get(sym)
    if sig is None and sym == "TMPV":
        sig = earnings_signals.get("TATAMOTORS")
    elif sig is None and sym == "TATAMOTORS":
        sig = earnings_signals.get("TMPV")
    return sig


def apply_signal_fusion(
    candidate: SignalCandidate,
    news_scores: Sequence[NewsScoreItem],
    config: Mapping[str, Any],
    now: datetime,
    *,
    earnings_signals: Mapping[str, EarningsSignalSnapshot] | None = None,
) -> FusionResult:
    """Evaluate candidate signal against multi-family fusion rules and recent news sentiment.

    Pure function: zero DB, zero network, zero wall-clock access.
    """
    fusion_enabled = bool(config.get("strategy.fusion.enabled", True))
    raw_conf = float(candidate.confidence)

    # If fusion is disabled, candidate passes through unchanged
    if not fusion_enabled:
        return FusionResult(
            candidate=candidate,
            passed=True,
            raw_confidence=raw_conf,
            composite_confidence=raw_conf,
            confirming_families=tuple(_get_technical_families(candidate)),
            confirming_news=(),
            conflicting_news=(),
            fusion_reasons=("Signal fusion disabled in config; standalone technical signal.",),
            rejection_reason=None,
            fused_candidate=candidate,
        )

    lookback_hours = float(config.get("strategy.fusion.news_lookback_hours", 24))
    lookback_sec = lookback_hours * 3600.0
    sentiment_threshold = float(config.get("strategy.fusion.news_sentiment_threshold", 0.20))
    min_families = int(config.get("strategy.fusion.min_agreement_families", 2))
    veto_on_negative = bool(config.get("strategy.fusion.veto_on_negative_news", True))
    fusion_mode = str(config.get("strategy.fusion.mode", "hybrid")).lower()

    now_utc = _normalize_dt(now)

    # Find news items for this ticker within the recency lookback window (with clock-skew tolerance)
    relevant_news: list[NewsScoreItem] = []
    sym_upper = candidate.symbol.upper()
    for item in news_scores:
        if item.ticker.upper() == sym_upper:
            item_ts = _normalize_dt(item.timestamp)
            age_sec = (now_utc - item_ts).total_seconds()
            if -30.0 <= age_sec <= lookback_sec:
                relevant_news.append(item)

    # Sort newest first
    relevant_news.sort(key=lambda x: _normalize_dt(x.timestamp), reverse=True)

    confirming_news: list[NewsScoreItem] = []
    conflicting_news: list[NewsScoreItem] = []

    for item in relevant_news:
        score = float(item.sentiment_score)
        label = item.sentiment_label.upper()

        if candidate.side is Side.BUY:
            if score >= sentiment_threshold and label != "BEARISH":
                confirming_news.append(item)
            elif score < 0.0 or label == "BEARISH":
                conflicting_news.append(item)
        elif candidate.side is Side.SELL:
            if score <= -sentiment_threshold and label != "BULLISH":
                confirming_news.append(item)
            elif score > 0.0 or label == "BULLISH":
                conflicting_news.append(item)

    # 1. Adverse News Veto Check (Direction-aware for both BUY and SELL)
    if conflicting_news:
        worst_conflict = max(conflicting_news, key=lambda x: abs(float(x.sentiment_score)))
        worst_score = float(worst_conflict.sentiment_score)
        worst_mat = worst_conflict.materiality.upper()
        worst_mat_score = float(worst_conflict.materiality_score)
        is_severe = (
            worst_mat == "HIGH"
            or worst_mat_score >= 0.70
            or abs(worst_score) >= 0.50
        )

        if veto_on_negative and (is_severe or worst_mat in ("HIGH", "MEDIUM")):
            head_txt = f": \"{worst_conflict.headline[:60]}\"" if worst_conflict.headline else ""
            rejection_msg = (
                f"Conflicting adverse news on {candidate.symbol}{head_txt} "
                f"(score {worst_score:+.2f}, {worst_mat} materiality) vetoes entry"
            )
            return FusionResult(
                candidate=candidate,
                passed=False,
                raw_confidence=raw_conf,
                composite_confidence=max(0.10, round(raw_conf - 0.30, 2)),
                confirming_families=tuple(_get_technical_families(candidate)),
                confirming_news=tuple(confirming_news),
                conflicting_news=tuple(conflicting_news),
                fusion_reasons=(rejection_msg,),
                rejection_reason=rejection_msg,
                fused_candidate=None,
            )

    # 2. Multi-Family Agreement Resolution
    confirming_families = _get_technical_families(candidate)
    fusion_reasons: list[str] = []
    composite_conf = raw_conf

    if confirming_news:
        confirming_families.append(SignalFamily.NEWS_SENTIMENT.value)
        best_news = max(confirming_news, key=lambda x: abs(float(x.sentiment_score)))
        best_score = float(best_news.sentiment_score)
        best_magnitude = abs(best_score)
        mat_mult = _materiality_multiplier(best_news.materiality, best_news.materiality_score)
        rel_mult = float(best_news.source_reliability)

        # Scale boost between +0.03 and +0.15 based on sentiment magnitude
        raw_boost = best_magnitude * 0.12 * mat_mult * rel_mult

        if conflicting_news:
            worst_conflict = max(conflicting_news, key=lambda x: abs(float(x.sentiment_score)))
            conflict_penalty = min(0.10, abs(float(worst_conflict.sentiment_score)) * 0.08)
            net_adjustment = round(max(-0.20, min(0.15, raw_boost - conflict_penalty)), 2)
            if net_adjustment >= 0.03:
                composite_conf = min(0.95, round(raw_conf + net_adjustment, 2))
                fusion_reasons.append(
                    f"News sentiment confirmation with mild conflict. Net confidence adjustment: "
                    f"{raw_conf:.2f} → {composite_conf:.2f} (+{net_adjustment:.2f})."
                )
            else:
                composite_conf = max(0.30, round(raw_conf + net_adjustment, 2))
                fusion_reasons.append(
                    f"Conflicting news offsets news confirmation. Net confidence adjustment: "
                    f"{raw_conf:.2f} → {composite_conf:.2f} ({net_adjustment:+.2f})."
                )
        else:
            boost = round(min(0.15, max(0.03, raw_boost)), 2)
            composite_conf = min(0.95, round(raw_conf + boost, 2))
            head_txt = f" \"{best_news.headline[:65]}\"" if best_news.headline else ""
            news_reason = (
                f"News sentiment confirmation{head_txt} (score {best_score:+.2f}, "
                f"{best_news.materiality} materiality, {best_news.event_type}). "
                f"Boosted confidence: {raw_conf:.2f} → {composite_conf:.2f} (+{boost:.2f})."
            )
            fusion_reasons.append(news_reason)
    else:
        # No confirming news found
        if conflicting_news and not veto_on_negative:
            # Mild conflict penalty
            penalty = 0.15
            composite_conf = max(0.30, round(raw_conf - penalty, 2))
            fusion_reasons.append(
                f"Conflicting news detected without veto; confidence penalized: "
                f"{raw_conf:.2f} → {composite_conf:.2f} (-{penalty:.2f})."
            )
        else:
            fusion_reasons.append(
                f"No recent news in {int(lookback_hours)}h window; standalone technical signal."
            )

    # 2b. Post-Announcement Earnings Surprise Integration (WP-52)
    esig = _lookup_earnings_signal(candidate.symbol, earnings_signals)
    veto_on_neg_earnings = bool(config.get("strategy.fusion.veto_on_negative_earnings", True))
    if esig is not None and candidate.side is Side.BUY:
        if esig.direction == "BEARISH" and veto_on_neg_earnings:
            rej_msg = (
                f"Negative earnings surprise on {candidate.symbol} "
                f"({esig.fiscal_quarter}, T+{esig.age_days}d, score {esig.surprise_score:+.2f}) "
                f"vetoes long entry"
            )
            return FusionResult(
                candidate=candidate,
                passed=False,
                raw_confidence=raw_conf,
                composite_confidence=max(0.10, round(raw_conf - 0.30, 2)),
                confirming_families=tuple(sorted(set(confirming_families))),
                confirming_news=tuple(confirming_news),
                conflicting_news=tuple(conflicting_news),
                fusion_reasons=(rej_msg,),
                rejection_reason=rej_msg,
                fused_candidate=None,
                earnings_signal=esig,
            )
        if esig.direction == "BULLISH" and esig.drift_eligible:
            confirming_families.append(SignalFamily.EARNINGS_SURPRISE.value)
            if candidate.strategy != "earnings_drift":
                e_boost = round(min(0.10, max(0.03, esig.surprise_score * 0.12)), 2)
                prev_conf = composite_conf
                composite_conf = min(0.95, round(composite_conf + e_boost, 2))
                fusion_reasons.append(
                    f"Post-earnings surprise confirmation ({esig.fiscal_quarter}, "
                    f"T+{esig.age_days}d, score {esig.surprise_score:+.2f}, "
                    f"PAT YoY {esig.yoy_pat_growth_pct:+.1f}%). "
                    f"Confidence: {prev_conf:.2f} → {composite_conf:.2f} (+{e_boost:.2f})."
                )
            else:
                fusion_reasons.append(
                    f"Earnings surprise family confirmed ({esig.fiscal_quarter}, "
                    f"T+{esig.age_days}d, score {esig.surprise_score:+.2f})."
                )

    # 3. Minimum Families Check
    unique_families = sorted(set(confirming_families))
    if fusion_mode == "strict" and SignalFamily.NEWS_SENTIMENT.value not in unique_families:
        rej = (
            f"Strict fusion requires news sentiment confirmation; "
            f"none found for {candidate.symbol}"
        )
        return FusionResult(
            candidate=candidate,
            passed=False,
            raw_confidence=raw_conf,
            composite_confidence=composite_conf,
            confirming_families=tuple(unique_families),
            confirming_news=(),
            conflicting_news=tuple(conflicting_news),
            fusion_reasons=tuple(fusion_reasons),
            rejection_reason=rej,
            fused_candidate=None,
            earnings_signal=esig,
        )

    if len(unique_families) < min_families:
        rej = (
            f"Insufficient independent signal families: {len(unique_families)} "
            f"< required {min_families} ({', '.join(unique_families)})"
        )
        return FusionResult(
            candidate=candidate,
            passed=False,
            raw_confidence=raw_conf,
            composite_confidence=composite_conf,
            confirming_families=tuple(unique_families),
            confirming_news=tuple(confirming_news),
            conflicting_news=tuple(conflicting_news),
            fusion_reasons=tuple(fusion_reasons),
            rejection_reason=rej,
            fused_candidate=None,
            earnings_signal=esig,
        )

    # 4. Construct Fused Candidate
    fused_reasons = list(candidate.reasons)
    fused_reasons.extend(fusion_reasons)

    fused_cand = replace(
        candidate,
        confidence=composite_conf,
        reasons=fused_reasons,
    )

    return FusionResult(
        candidate=candidate,
        passed=True,
        raw_confidence=raw_conf,
        composite_confidence=composite_conf,
        confirming_families=tuple(unique_families),
        confirming_news=tuple(confirming_news),
        conflicting_news=tuple(conflicting_news),
        fusion_reasons=tuple(fusion_reasons),
        rejection_reason=None,
        fused_candidate=fused_cand,
        earnings_signal=esig,
    )
