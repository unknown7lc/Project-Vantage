"""Pre-trade risk checks, position sizing, and decision record generation via RiskEngine (M8)."""

from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from app.engine.tick import compute_session_pnl
from app.paper.account import EntryOrder, PaperAccount
from app.risk.engine import RiskEngine
from app.risk.models import (
    MarketRiskState,
    PortfolioRiskContext,
    RiskApproval,
    RiskRejection,
)
from app.strategy.base import SignalCandidate
from app.strategy.fusion import apply_signal_fusion
from app.strategy.journal import DecisionRecord, format_reasoning, generate_decision_id


def size_and_audit(
    candidate: SignalCandidate,
    account: PaperAccount,
    now: datetime,
    config: Mapping[str, Any],
    seq: int = 1,
    market_state: MarketRiskState | None = None,
    risk_engine: RiskEngine | None = None,
    profile_id: str = "",
    *,
    daily_realized_pnl_paise: int | None = None,
    start_of_day_equity_paise: int | None = None,
) -> tuple[EntryOrder | None, DecisionRecord]:
    """Apply Signal Fusion v2 and autonomous 11-gate risk assessment, size position, and audit."""
    if market_state is None:
        market_state = MarketRiskState(
            now=now,
            quote_timestamps={candidate.symbol: now},
        )

    # 1. Step 2: Signal Fusion v2 (M5/M6 + WP-52 Earnings)
    fusion_res = apply_signal_fusion(
        candidate=candidate,
        news_scores=market_state.news_scores,
        config=config,
        now=now,
        earnings_signals=market_state.earnings_signals or None,
    )

    if not fusion_res.passed:
        rej_msg = fusion_res.rejection_reason or "Blocked by signal fusion rules"
        verdict = f"Blocked entry on {candidate.symbol}: {rej_msg}."
        risk_checks = [("FUSION Signal Fusion v2", rej_msg, False)]
        decision = DecisionRecord(
            id=generate_decision_id(now, candidate.symbol, profile_id, seq),
            symbol=candidate.symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(fusion_res.composite_confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=fusion_res.composite_confidence,
                raw_confidence=fusion_res.raw_confidence,
                confirming_families=fusion_res.confirming_families,
                confirming_news=fusion_res.confirming_news,
                conflicting_news=fusion_res.conflicting_news,
                fusion_reasons=fusion_res.fusion_reasons,
                risk_checks=risk_checks,
                verdict=verdict,
            ),
            ts=now,
        )
        return None, decision

    effective_candidate = fusion_res.fused_candidate or candidate

    # 2. Step 3: M8 Autonomous Risk Gates
    now_aware = now if now.tzinfo is not None else now.replace(tzinfo=UTC)
    if daily_realized_pnl_paise is not None and start_of_day_equity_paise is not None:
        portfolio = PortfolioRiskContext.from_account(
            account,
            daily_realized_pnl_paise=daily_realized_pnl_paise,
            start_of_day_equity_paise=start_of_day_equity_paise,
            as_of=now_aware,
        )
    else:
        daily_realized, sod_equity = compute_session_pnl(account, now_aware)
        portfolio = PortfolioRiskContext.from_account(
            account,
            daily_realized_pnl_paise=(
                daily_realized_pnl_paise
                if daily_realized_pnl_paise is not None
                else daily_realized
            ),
            start_of_day_equity_paise=(
                start_of_day_equity_paise
                if start_of_day_equity_paise is not None
                else sod_equity
            ),
            as_of=now_aware,
        )
    engine = risk_engine or RiskEngine(config=config, fee_schedule=account.fee_schedule)
    assessment = engine.assess(effective_candidate, portfolio, market_state, config=config, seq=seq)

    if isinstance(assessment, RiskApproval):
        order = assessment.to_order()
        risk_checks = [
            (f"{g.gate_id} {g.name}", g.message, g.passed)
            for g in assessment.gate_results
        ]
        order_type_str = "LIMIT" if order.limit_price is not None else "MARKET"
        price_str = f"₹{assessment.entry_price:.2f}"
        verdict = (
            f"Passed pre-trade risk checks (RC-01 to RC-11). Routed {order_type_str} "
            f"{candidate.side.value} {assessment.quantity} {candidate.symbol} @ {price_str}. "
            f"Issued HMAC-signed RiskApproval #{assessment.approval_id}."
        )
        decision = DecisionRecord(
            id=generate_decision_id(now, candidate.symbol, profile_id, seq),
            symbol=candidate.symbol,
            strategy=candidate.strategy,
            action="ENTER_LONG",
            risk_gate_result="PASSED",
            confidence_score=Decimal(str(effective_candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=float(effective_candidate.confidence),
                raw_confidence=fusion_res.raw_confidence,
                confirming_families=fusion_res.confirming_families,
                confirming_news=fusion_res.confirming_news,
                conflicting_news=fusion_res.conflicting_news,
                fusion_reasons=fusion_res.fusion_reasons,
                risk_checks=risk_checks,
                verdict=verdict,
            ),
            ts=now,
        )
        return order, decision

    assert isinstance(assessment, RiskRejection)
    risk_checks = [
        (f"{g.gate_id} {g.name}", g.message, g.passed)
        for g in assessment.gate_results
    ]
    verdict = f"Blocked entry on {candidate.symbol}: {assessment.reasons[0]}."
    decision = DecisionRecord(
        id=generate_decision_id(now, candidate.symbol, profile_id, seq),
        symbol=candidate.symbol,
        strategy=candidate.strategy,
        action="SKIP_ENTRY",
        risk_gate_result="BLOCKED",
        confidence_score=Decimal(str(effective_candidate.confidence)),
        llm_reasoning=format_reasoning(
            reasons=candidate.reasons,
            confidence=float(effective_candidate.confidence),
            raw_confidence=fusion_res.raw_confidence,
            confirming_families=fusion_res.confirming_families,
            confirming_news=fusion_res.confirming_news,
            conflicting_news=fusion_res.conflicting_news,
            fusion_reasons=fusion_res.fusion_reasons,
            risk_checks=risk_checks,
            verdict=verdict,
        ),
        ts=now,
    )
    return None, decision
