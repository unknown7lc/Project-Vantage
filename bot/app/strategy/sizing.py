"""Pre-trade risk checks, position sizing, and decision record generation via RiskEngine (M8)."""

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.paper.account import EntryOrder, PaperAccount
from app.risk.engine import RiskEngine
from app.risk.models import (
    MarketRiskState,
    PortfolioRiskContext,
    RiskApproval,
    RiskRejection,
)
from app.strategy.base import SignalCandidate
from app.strategy.journal import DecisionRecord, format_reasoning, generate_decision_id


def size_and_audit(
    candidate: SignalCandidate,
    account: PaperAccount,
    now: datetime,
    config: Mapping[str, Any],
    seq: int = 1,
    market_state: MarketRiskState | None = None,
    risk_engine: RiskEngine | None = None,
) -> tuple[EntryOrder | None, DecisionRecord]:
    """Apply autonomous 11-gate risk assessment, size position, and produce decision audit."""
    if market_state is None:
        market_state = MarketRiskState(
            now=now,
            quote_timestamps={candidate.symbol: now},
        )
    elif candidate.symbol not in market_state.quote_timestamps:
        market_state.quote_timestamps[candidate.symbol] = now

    portfolio = PortfolioRiskContext.from_account(account)
    engine = risk_engine or RiskEngine(config=config, fee_schedule=account.fee_schedule)
    assessment = engine.assess(candidate, portfolio, market_state, config=config, seq=seq)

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
            id=generate_decision_id(now, candidate.symbol, seq),
            symbol=candidate.symbol,
            strategy=candidate.strategy,
            action="ENTER_LONG",
            risk_gate_result="PASSED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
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
        id=generate_decision_id(now, candidate.symbol, seq),
        symbol=candidate.symbol,
        strategy=candidate.strategy,
        action="SKIP_ENTRY",
        risk_gate_result="BLOCKED",
        confidence_score=Decimal(str(candidate.confidence)),
        llm_reasoning=format_reasoning(
            reasons=candidate.reasons,
            confidence=candidate.confidence,
            risk_checks=risk_checks,
            verdict=verdict,
        ),
        ts=now,
    )
    return None, decision
