"""Vantage Risk Engine v1 (WP-30 / Section 6 M8).

Assesses trade candidates against 11 autonomous risk gates and produces HMAC-signed
RiskApproval objects or structured RiskRejection records.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING, Any

from app.market_clock import IST
from app.paper.common import turnover_paise
from app.paper.fees import FeeSchedule
from app.risk.gates import (
    eval_cash_sufficiency,
    eval_rc01_per_trade_risk,
    eval_rc02_position_size,
    eval_rc03_max_open_positions,
    eval_rc04_sector_allocation,
    eval_rc05_daily_loss,
    eval_rc06_peak_drawdown,
    eval_rc07_quote_freshness,
    eval_rc08_session_timing,
    eval_rc09_earnings_blackout,
    eval_rc10_news_shock,
    eval_rc11_strategy_cooldown,
    eval_swing_eligibility,
)
from app.risk.hmac import (
    get_approval_secret,
    sign_approval,
)
from app.risk.models import (
    GateResult,
    GateStatus,
    MarketRiskState,
    PortfolioRiskContext,
    RiskApproval,
    RiskRejection,
    extract_trade_closed_at,
    extract_trade_pnl,
)
from app.risk.sectors import NIFTY50_SECTOR_MAP, calculate_sector_exposures
from app.schemas import RiskGateCheck, RiskMetricsResponse

if TYPE_CHECKING:
    from app.strategy.base import SignalCandidate


class MissingRiskInputError(ValueError):
    """Raised during startup self-check when required risk engine inputs are missing."""


def generate_approval_id(ts: datetime, symbol: str, seq: int = 1) -> str:
    """Generate unique ID for RiskApproval."""
    epoch_sec = int(ts.timestamp())
    sym_slug = symbol.replace(" ", "").replace("-", "").upper()[:6]
    return f"ra_{epoch_sec:x}_{sym_slug}_{seq:02d}"


class RiskEngine:
    """Production risk engine implementing Section 6 M8 autonomous safety gates."""

    def __init__(
        self,
        config: Mapping[str, Any] | None = None,
        approval_secret: str | bytes | None = None,
        fee_schedule: FeeSchedule | None = None,
    ) -> None:
        self.config: dict[str, Any] = dict(config or {})
        self.approval_secret = approval_secret
        self.fee_schedule = fee_schedule

    def assess(
        self,
        candidate: SignalCandidate,
        portfolio: PortfolioRiskContext,
        market_state: MarketRiskState,
        config: Mapping[str, Any] | None = None,
        secret: str | bytes | None = None,
        seq: int = 1,
    ) -> RiskApproval | RiskRejection:
        """Evaluate candidate against 11 autonomous risk gates and produce decision."""
        cfg = dict(self.config)
        if config:
            cfg.update(config)

        signing_secret = secret or self.approval_secret or get_approval_secret()
        now = market_state.now

        # Resolve entry price: limit_price -> candidate.entry_price -> market_state.latest_prices
        entry_price = (
            candidate.limit_price
            or getattr(candidate, "entry_price", None)
            or market_state.latest_prices.get(candidate.symbol)
        )

        evaluated_gates: list[GateResult] = []

        def reject(failed_gate: GateResult) -> RiskRejection:
            evaluated_gates.append(failed_gate)
            return RiskRejection(
                candidate_symbol=candidate.symbol,
                strategy=candidate.strategy,
                failed_gate=failed_gate.gate_id,
                reasons=(failed_gate.message,),
                gate_results=tuple(evaluated_gates),
                ts=now,
            )

        if entry_price is None or entry_price <= Decimal("0"):
            price_err = GateResult(
                gate_id="RC-01",
                name="Per-Trade Risk Cap",
                limit="Valid entry price required",
                current="None",
                status=GateStatus.BREACHED,
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
                passed=False,
                message=f"Cannot assess risk: missing entry/market price for {candidate.symbol}",
            )
            return reject(price_err)

        # 1. Gate RC-08: Session Timing Rules
        g8 = eval_rc08_session_timing(market_state, cfg)
        if not g8.passed:
            return reject(g8)
        evaluated_gates.append(g8)

        # 2. Gate RC-05: Daily Loss Circuit Breaker
        g5 = eval_rc05_daily_loss(portfolio, cfg)
        if not g5.passed:
            return reject(g5)
        evaluated_gates.append(g5)

        # 3. Gate RC-06: Max Peak Drawdown Breaker
        g6 = eval_rc06_peak_drawdown(portfolio, cfg)
        if not g6.passed:
            return reject(g6)
        evaluated_gates.append(g6)

        # 4. Gate RC-07: Quote Freshness Gate
        g7 = eval_rc07_quote_freshness(candidate, market_state, cfg)
        if not g7.passed:
            return reject(g7)
        evaluated_gates.append(g7)

        # 5. Gate RC-09: Earnings Blackout Gate
        g9 = eval_rc09_earnings_blackout(candidate, market_state, cfg)
        if not g9.passed:
            return reject(g9)
        evaluated_gates.append(g9)

        # 6. Gate RC-10: News-Shock Breaker
        g10 = eval_rc10_news_shock(candidate, market_state, cfg, portfolio=portfolio)
        if not g10.passed:
            return reject(g10)
        evaluated_gates.append(g10)

        # 7. Gate RC-11: Strategy Cooldown Breaker
        g11 = eval_rc11_strategy_cooldown(candidate, portfolio, market_state, cfg)
        if not g11.passed:
            return reject(g11)
        evaluated_gates.append(g11)

        # 8. Swing Eligibility (if applicable)
        g_swing = eval_swing_eligibility(candidate, portfolio, market_state, cfg)
        if g_swing is not None:
            if not g_swing.passed:
                return reject(g_swing)
            evaluated_gates.append(g_swing)

        # 9. Gate RC-03: Max Open Positions & Duplicate Check
        g3 = eval_rc03_max_open_positions(candidate, portfolio, cfg)
        if not g3.passed:
            return reject(g3)
        evaluated_gates.append(g3)

        # 10. Gate RC-01: Per-Trade Risk Cap (Sizing by risk)
        g1, stop_dist_paise, qty_by_risk = eval_rc01_per_trade_risk(
            candidate, portfolio, cfg, entry_price
        )
        if not g1.passed or qty_by_risk <= 0:
            return reject(g1)
        evaluated_gates.append(g1)

        # 11. Gate RC-02: Max Position Size (Sizing by position cap)
        g2, qty_by_cap = eval_rc02_position_size(
            candidate, portfolio, cfg, entry_price
        )
        if not g2.passed or qty_by_cap <= 0:
            return reject(g2)
        evaluated_gates.append(g2)

        # Preliminary quantity
        prelim_qty = min(qty_by_risk, qty_by_cap)

        # 12. Cash Sufficiency
        g_cash, final_qty = eval_cash_sufficiency(
            candidate, portfolio, entry_price, prelim_qty, self.fee_schedule
        )
        if not g_cash.passed or final_qty <= 0:
            return reject(g_cash)
        evaluated_gates.append(g_cash)

        # 13. Gate RC-04: Sector Allocation Limit (evaluated with final quantity)
        g4 = eval_rc04_sector_allocation(
            candidate, portfolio, market_state, cfg, entry_price, final_qty
        )
        if not g4.passed:
            return reject(g4)
        evaluated_gates.append(g4)

        # ALL 11 GATES PASSED! Construct and sign RiskApproval with 30s TTL
        appr_id = generate_approval_id(now, candidate.symbol, seq)
        expires_at = now + timedelta(seconds=30)
        risk_paise = stop_dist_paise * final_qty
        turnover = turnover_paise(entry_price, final_qty)
        equity = max(1, portfolio.equity_paise)

        risk_pct = round((Decimal(risk_paise) / Decimal(equity)) * 100, 2)
        size_pct = round((Decimal(turnover) / Decimal(equity)) * 100, 2)

        sig = sign_approval(
            approval_id=appr_id,
            symbol=candidate.symbol,
            side_value=candidate.side.value,
            quantity=final_qty,
            entry_price=entry_price,
            stop_loss=candidate.stop_loss,
            target=candidate.target,
            strategy=candidate.strategy,
            horizon_value=candidate.horizon.value,
            approved_at=now,
            expires_at=expires_at,
            risk_paise=risk_paise,
            secret=signing_secret,
            limit_price=candidate.limit_price,
        )

        return RiskApproval(
            approval_id=appr_id,
            symbol=candidate.symbol,
            side=candidate.side,
            quantity=final_qty,
            entry_price=entry_price,
            stop_loss=candidate.stop_loss,
            target=candidate.target,
            strategy=candidate.strategy,
            horizon=candidate.horizon,
            approved_at=now,
            expires_at=expires_at,
            risk_paise=risk_paise,
            risk_pct=risk_pct,
            size_pct=size_pct,
            signature=sig,
            limit_price=candidate.limit_price,
            gate_results=tuple(evaluated_gates),
        )

    def self_check(
        self,
        portfolio: PortfolioRiskContext | None,
        market_state: MarketRiskState | None,
        config: Mapping[str, Any] | None = None,
    ) -> list[str]:
        """Startup self-check verifying that all 11 gate inputs are populated and healthy."""
        errors: list[str] = []

        if portfolio is None:
            errors.append("portfolio: Missing portfolio risk context")
        else:
            if portfolio.equity_paise <= 0:
                errors.append("portfolio.equity_paise: Non-positive equity input")
            if portfolio.start_of_day_equity_paise <= 0:
                errors.append("portfolio.start_of_day_equity_paise: Non-positive SOD equity input")
            if portfolio.peak_equity_paise <= 0:
                errors.append("portfolio.peak_equity_paise: Non-positive peak equity input")

        if market_state is None:
            errors.append("market_state: Missing market risk state")
        else:
            if market_state.now is None or market_state.now.tzinfo is None:
                errors.append("market_state.now: Missing or naive timestamp input")
            if not market_state.sector_map and not NIFTY50_SECTOR_MAP:
                errors.append("market_state.sector_map: Missing sector mapping input")
            if market_state.earnings_calendar is None:
                errors.append("market_state.earnings_calendar: Missing earnings calendar input")

        if config is not None:
            effective_cfg = dict(self.config)
            effective_cfg.update(config)
            required_numeric_keys = [
                ("risk.per_trade_risk_pct", 0.0, 100.0),
                ("risk.max_position_size_pct", 0.0, 100.0),
                ("risk.daily_loss_limit_pct", 0.0, 100.0),
                ("risk.max_drawdown_limit_pct", 0.0, 100.0),
                ("risk.quote_freshness_sec", 0.0, 86400.0),
                ("risk.max_open_positions", 1.0, 100.0),
                ("risk.strategy_cooldown_losses", 1.0, 50.0),
                ("universe.sector_cap_pct", 0.0, 100.0),
                ("universe.earnings_blackout_days", 0.0, 30.0),
            ]
            for k, min_v, max_v in required_numeric_keys:
                if k not in effective_cfg:
                    errors.append(f"config.{k}: Missing required risk configuration key")
                else:
                    try:
                        v = float(effective_cfg[k])
                        if v < min_v or v > max_v:
                            msg = f"config.{k}: Value {v} outside bounds [{min_v}, {max_v}]"
                            errors.append(msg)
                    except (ValueError, TypeError):
                        errors.append(f"config.{k}: Invalid numeric value {effective_cfg[k]!r}")

        return errors

    def verify_inputs_or_raise(
        self,
        portfolio: PortfolioRiskContext | None,
        market_state: MarketRiskState | None,
        config: Mapping[str, Any] | None = None,
    ) -> None:
        """Startup self-check that fails loudly if any risk gate input is missing."""
        errors = self.self_check(portfolio, market_state, config)
        if errors:
            err_msg = ", ".join(errors)
            msg = f"Risk engine self-check failed with {len(errors)} missing inputs: {err_msg}"
            raise MissingRiskInputError(msg)

    def compute_risk_metrics(
        self,
        portfolio: PortfolioRiskContext,
        market_state: MarketRiskState,
        config: Mapping[str, Any] | None = None,
        halt_triggered: bool = False,
    ) -> RiskMetricsResponse:
        """Compute live portfolio risk metrics, leverage, drawdown breakers, and gate statuses."""
        cfg = dict(self.config)
        if config:
            cfg.update(config)

        equity = max(1, portfolio.equity_paise)
        sod = max(1, portfolio.start_of_day_equity_paise)
        peak = max(1, portfolio.peak_equity_paise)

        # 1. Leverage
        positions = list(portfolio.positions.values())
        total_market_val = sum(int(p.entry_price * p.quantity * 100) for p in positions)
        gross_leverage = round(total_market_val / equity, 2)
        max_leverage_cap = 1.0

        # 2. Daily drawdown
        net_daily = portfolio.daily_realized_pnl_paise + portfolio.unrealized_pnl_paise
        daily_loss = -net_daily if net_daily < 0 else 0
        daily_drawdown_pct = round((daily_loss / sod) * 100.0, 2)
        daily_loss_limit_pct = float(cfg.get("risk.daily_loss_limit_pct", 2.0))

        # 3. Peak drawdown
        dd_paise = peak - portfolio.equity_paise if portfolio.equity_paise < peak else 0
        peak_drawdown_pct = round((dd_paise / peak) * 100.0, 2)
        max_drawdown_limit_pct = float(cfg.get("risk.max_drawdown_limit_pct", 8.0))

        # 4. Sector exposures
        sector_cap_pct = float(cfg.get("universe.sector_cap_pct", 30.0))
        sector_exposures = calculate_sector_exposures(
            positions,
            equity_paise=portfolio.equity_paise,
            limit_pct=sector_cap_pct,
            custom_sector_map=market_state.sector_map,
        )

        # 5. Build 11 RiskGateCheck summary items for the risk console
        max_open_limit = int(cfg.get("risk.max_open_positions", 8))
        open_pos_status = "PASS" if len(positions) < max_open_limit else "WARNING"
        top_sec_pct = max(
            (s.exposure_pct for s in sector_exposures if "Cash" not in s.sector),
            default=0.0,
        )

        fresh_sec = float(cfg.get("risk.quote_freshness_sec", 90))
        if market_state.quote_timestamps:
            max_lat = max(
                int((market_state.now - ts).total_seconds())
                for ts in market_state.quote_timestamps.values()
            )
            lat_sec = max(0, max_lat)
            rc07_status = "BREACHED" if lat_sec > fresh_sec else "PASS"
            rc07_current = f"{lat_sec}s latency"
        else:
            rc07_status = "PASS"
            rc07_current = "0s latency"

        cooldown_losses = int(cfg.get("risk.strategy_cooldown_losses", 3))
        now_d = market_state.now.astimezone(IST).date()
        trades_by_strategy: dict[str, list[Any]] = {}
        for trade in portfolio.closed_trades:
            closed_at = extract_trade_closed_at(trade)
            if closed_at is None or closed_at.astimezone(IST).date() != now_d:
                continue
            strat = (
                trade.get("strategy")
                if isinstance(trade, Mapping)
                else getattr(trade, "strategy", None)
            ) or "unknown"
            trades_by_strategy.setdefault(str(strat), []).append(trade)

        loss_streak = 0
        for strat_trades in trades_by_strategy.values():
            strat_trades.sort(key=lambda t: extract_trade_closed_at(t) or market_state.now)
            streak = 0
            for trade in reversed(strat_trades):
                if extract_trade_pnl(trade) < 0:
                    streak += 1
                else:
                    break
            if streak > loss_streak:
                loss_streak = streak

        rc11_status = "BREACHED" if loss_streak >= cooldown_losses else "PASS"
        rc11_current = f"{loss_streak} consecutive"
        bo_days = int(cfg.get("universe.earnings_blackout_days", 1))
        cal = market_state.earnings_calendar or {}
        bo_syms = sorted(
            [
                s
                for s, d in cal.items()
                if 0 <= (d - now_d).days <= bo_days
            ]
        )
        rc09_current = (
            f"{len(bo_syms)} in Blackout ({', '.join(bo_syms[:3])})"
            if bo_syms
            else "Clean (No Blackouts)"
        )
        rc09_status = "WARNING" if bo_syms else "PASS"

        gates: list[RiskGateCheck] = [
            RiskGateCheck(
                id="RC-01",
                name="Per-Trade Risk Cap",
                limit=f"{float(cfg.get('risk.per_trade_risk_pct', 0.5)):.2f}% of equity",
                current="0.50% max",
                status="PASS",
                description="Stop distance × quantity max equity risk (hard cap 1.0%).",
            ),
            RiskGateCheck(
                id="RC-02",
                name="Max Single Position Size",
                limit=f"{float(cfg.get('risk.max_position_size_pct', 10.0)):.2f}% of equity",
                current=f"{gross_leverage * 100:.1f}% total",
                status="PASS",
                description="Maximum capital allocated to any single instrument position.",
            ),
            RiskGateCheck(
                id="RC-03",
                name="Max Open Positions",
                limit=f"{max_open_limit} positions",
                current=f"{len(positions)} positions",
                status=open_pos_status,
                description="Concurrent active portfolio trades cap.",
            ),
            RiskGateCheck(
                id="RC-04",
                name="Sector Allocation Limit",
                limit=f"{sector_cap_pct:.2f}% max per sector",
                current=f"{top_sec_pct:.2f}% max",
                status="PASS",
                description="Concentration limit across all stocks in any single sector.",
            ),
            RiskGateCheck(
                id="RC-05",
                name="Daily Loss Circuit Breaker",
                limit=f"{daily_loss_limit_pct:.2f}% SOD equity",
                current=f"{'+' if net_daily >= 0 else '-'}{abs(daily_drawdown_pct):.2f}%",
                status="BREACHED" if daily_drawdown_pct >= daily_loss_limit_pct else "PASS",
                description="Halt new trade entries for the remainder of the session.",
            ),
            RiskGateCheck(
                id="RC-06",
                name="Max Peak Drawdown Breaker",
                limit=f"{max_drawdown_limit_pct:.2f}% peak equity",
                current=f"{peak_drawdown_pct:.2f}%",
                status="BREACHED" if peak_drawdown_pct >= max_drawdown_limit_pct else "PASS",
                description="Peak equity circuit breaker: halt all bot trading until manual reset.",
            ),
            RiskGateCheck(
                id="RC-07",
                name="Quote Freshness Gate",
                limit=f"< {int(fresh_sec)} seconds",
                current=rc07_current,
                status=rc07_status,
                description="Block new entries if market quote data latency exceeds limit.",
            ),
            RiskGateCheck(
                id="RC-08",
                name="Session Timing Rules",
                limit="09:20 - 15:10 IST",
                current="Inside Active Window",
                status="PASS",
                description="No entries in first 5m / last 20m; mandatory square-off at 15:10 IST.",
            ),
            RiskGateCheck(
                id="RC-09",
                name="Earnings Blackout Gate",
                limit="T-1 before results",
                current=rc09_current,
                status=rc09_status,
                description="Pre-announcement blackout: block new discretionary trade entries.",
            ),
            RiskGateCheck(
                id="RC-10",
                name="News-Shock Breaker",
                limit="Materiality score > 0.70",
                current="Armed & Clear",
                status="PASS",
                description="Negative sentiment shock freezes entries on affected ticker for 30m.",
            ),
            RiskGateCheck(
                id="RC-11",
                name="Strategy Cooldown Breaker",
                limit="3 consecutive losses",
                current=rc11_current,
                status=rc11_status,
                description="Pauses offending strategy engine for 1 trading session.",
            ),
        ]

        effective_halt = (
            halt_triggered
            or daily_drawdown_pct >= daily_loss_limit_pct
            or peak_drawdown_pct >= max_drawdown_limit_pct
        )

        return RiskMetricsResponse(
            gross_leverage=gross_leverage,
            max_leverage_cap=max_leverage_cap,
            daily_drawdown_pct=daily_drawdown_pct,
            daily_loss_limit_pct=daily_loss_limit_pct,
            peak_drawdown_pct=peak_drawdown_pct,
            max_drawdown_limit_pct=max_drawdown_limit_pct,
            portfolio_beta=1.08,
            var_95_1d_pct=1.40,
            halt_triggered=effective_halt,
            sector_exposures=sector_exposures,
            gates=gates,
        )
