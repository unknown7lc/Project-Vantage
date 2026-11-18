"""Pre-trade risk checks, position sizing, and decision record generation."""

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.paper.account import EntryOrder, PaperAccount
from app.paper.common import turnover_paise
from app.paper.fees import compute_fees
from app.strategy.base import SignalCandidate
from app.strategy.journal import DecisionRecord, format_reasoning, generate_decision_id


def size_and_audit(
    candidate: SignalCandidate,
    account: PaperAccount,
    now: datetime,
    config: Mapping[str, Any],
    seq: int = 1,
) -> tuple[EntryOrder | None, DecisionRecord]:
    """Apply pre-trade risk checks, size position, and produce decision audit record."""
    risk_checks: list[tuple[str, str, bool]] = []
    symbol = candidate.symbol
    entry_price = candidate.limit_price or candidate.stop_loss
    equity_paise = account.equity_paise()

    # 1. Duplicate check (position exists)
    has_pos = any(
        p.symbol == symbol and p.horizon is candidate.horizon for p in account.positions.values()
    )
    if has_pos:
        pos_msg = f"Position already open for {symbol} ({candidate.horizon.value})"
        risk_checks.append(("RC-00 Position Exists", pos_msg, False))
        decision = DecisionRecord(
            id=generate_decision_id(now, symbol, seq),
            symbol=symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
                risk_checks=risk_checks,
                verdict=f"Blocked entry on {symbol}: position already open.",
            ),
            ts=now,
        )
        return None, decision

    # 2. Duplicate check (pending order exists)
    has_pending = any(p.order.symbol == symbol for p in getattr(account, "_pending_entries", ()))
    if has_pending:
        risk_checks.append(
            ("RC-00 Pending Order", f"Order already queued for {symbol}", False)
        )
        decision = DecisionRecord(
            id=generate_decision_id(now, symbol, seq),
            symbol=symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
                risk_checks=risk_checks,
                verdict=f"Blocked entry on {symbol}: pending entry already queued.",
            ),
            ts=now,
        )
        return None, decision

    # 3. Max open positions
    max_positions = int(config.get("risk.max_open_positions", 8))
    active_count = len(account.positions)
    if active_count >= max_positions:
        cap_msg = f"Portfolio count ({active_count}) at cap ({max_positions})"
        risk_checks.append(("RC-03 Max Open Positions", cap_msg, False))
        decision = DecisionRecord(
            id=generate_decision_id(now, symbol, seq),
            symbol=symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
                risk_checks=risk_checks,
                verdict=f"Blocked entry on {symbol}: max open positions ({max_positions}) reached.",
            ),
            ts=now,
        )
        return None, decision
    risk_checks.append(
        ("RC-03 Max Open Positions", f"Open positions {active_count} < cap {max_positions}", True)
    )

    # 4. Position Sizing
    per_trade_risk_pct = Decimal(str(config.get("risk.per_trade_risk_pct", "0.5")))
    max_position_size_pct = Decimal(str(config.get("risk.max_position_size_pct", "10.0")))

    stop_dist = abs(entry_price - candidate.stop_loss)
    stop_dist_paise = int(stop_dist * 100)
    if stop_dist_paise <= 0:
        risk_checks.append(("RC-01 Per-Trade Risk", "Invalid stop distance <= 0", False))
        decision = DecisionRecord(
            id=generate_decision_id(now, symbol, seq),
            symbol=symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
                risk_checks=risk_checks,
                verdict=f"Blocked entry on {symbol}: zero stop distance.",
            ),
            ts=now,
        )
        return None, decision

    risk_budget_paise = int(Decimal(equity_paise) * per_trade_risk_pct / Decimal(100))
    qty_by_risk = risk_budget_paise // stop_dist_paise

    share_price_paise = int(entry_price * 100)
    max_pos_paise = int(Decimal(equity_paise) * max_position_size_pct / Decimal(100))
    qty_by_cap = max_pos_paise // share_price_paise if share_price_paise > 0 else 0

    qty = min(qty_by_risk, qty_by_cap)

    # Cash sufficiency
    if qty > 0:
        turnover = turnover_paise(entry_price, qty)
        fees = compute_fees(
            candidate.side, candidate.horizon, turnover, schedule=account.fee_schedule
        )
        while qty > 0 and account.cash_paise < turnover + fees.total:
            qty -= 1
            if qty > 0:
                turnover = turnover_paise(entry_price, qty)
                fees = compute_fees(
                    candidate.side, candidate.horizon, turnover, schedule=account.fee_schedule
                )

    if qty <= 0:
        cash_inr = account.cash_paise / 100
        risk_checks.append(
            ("RC-05 Cash Sufficiency", f"Cash ₹{cash_inr:.2f} insufficient for min lot", False)
        )
        decision = DecisionRecord(
            id=generate_decision_id(now, symbol, seq),
            symbol=symbol,
            strategy=candidate.strategy,
            action="SKIP_ENTRY",
            risk_gate_result="BLOCKED",
            confidence_score=Decimal(str(candidate.confidence)),
            llm_reasoning=format_reasoning(
                reasons=candidate.reasons,
                confidence=candidate.confidence,
                risk_checks=risk_checks,
                verdict=f"Blocked entry on {symbol}: insufficient cash.",
            ),
            ts=now,
        )
        return None, decision

    actual_risk_paise = stop_dist_paise * qty
    actual_risk_pct = (Decimal(actual_risk_paise) / Decimal(equity_paise)) * 100
    risk_msg = (
        f"Stop distance ₹{stop_dist:.2f} × {qty} = ₹{actual_risk_paise / 100:.2f} "
        f"({actual_risk_pct:.2f}% <= {per_trade_risk_pct}% cap)"
    )
    risk_checks.append(("RC-01 Per-Trade Risk", risk_msg, True))

    actual_size_paise = turnover_paise(entry_price, qty)
    actual_size_pct = (Decimal(actual_size_paise) / Decimal(equity_paise)) * 100
    size_msg = (
        f"Allocation ₹{actual_size_paise / 100:.2f} "
        f"({actual_size_pct:.2f}% <= {max_position_size_pct}% limit)"
    )
    risk_checks.append(("RC-02 Max Position Size", size_msg, True))

    order = EntryOrder(
        symbol=symbol,
        side=candidate.side,
        quantity=qty,
        stop_loss=candidate.stop_loss,
        target=candidate.target,
        strategy=candidate.strategy,
        horizon=candidate.horizon,
        limit_price=candidate.limit_price,
    )

    order_type_str = "LIMIT" if order.limit_price is not None else "MARKET"
    verdict = (
        f"Passed pre-trade risk checks. Routed {order_type_str} "
        f"{candidate.side.value} {qty} {symbol} @ ₹{entry_price:.2f}."
    )

    decision = DecisionRecord(
        id=generate_decision_id(now, symbol, seq),
        symbol=symbol,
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
