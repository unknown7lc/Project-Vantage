"""WP-22 per-profile paper account: cash, pending orders, fills against bars, fees, P&L.

One PaperAccount per profile. The engine feeds it 1-minute bars one symbol at a time with
`on_bar(symbol, bar)`; orders queued earlier execute against the bar they meet, never against
the bar that produced the decision. Order of events within one bar:
  1. queued exit requests (time stop, square-off) fill at the bar open;
  2. queued entry orders fill (market at the open, limit when reached);
  3. stops and targets of open positions are checked, except for positions a limit order filled
     on this very bar (the intrabar time of that fill is unknown, so they wait one bar).
Money is integer paise. Cash falls by the full turnover of a buy and rises by the proceeds of a
short sale; a new position needs cash for its whole turnover plus fees.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Self

from app.paper.accounting import (
    ClosedTrade,
    Position,
    close_position,
    market_value_paise,
    open_position,
    unrealized_pnl_paise,
)
from app.paper.common import ExitReason, Horizon, OrderType, Side, turnover_paise
from app.paper.fees import DEFAULT_FEE_SCHEDULE, FeeBreakdown, FeeSchedule, compute_fees
from app.paper.fills import Bar, Fill, FillModel, evaluate_bracket, fill_market, try_fill_limit

IST = timezone(timedelta(hours=5, minutes=30), "IST")
STATUS_FILLED = "FILLED"
STATUS_REJECTED = "REJECTED"
SNAPSHOT_VERSION = 1


@dataclass(frozen=True, slots=True)
class EntryOrder:
    """A request to open a position. `limit_price` None means a market order."""

    symbol: str
    side: Side
    quantity: int
    stop_loss: Decimal
    target: Decimal
    strategy: str
    horizon: Horizon
    limit_price: Decimal | None = None
    approval: Any | None = None

    @property
    def order_type(self) -> OrderType:
        return OrderType.MARKET if self.limit_price is None else OrderType.LIMIT


@dataclass(frozen=True, slots=True)
class OrderEvent:
    """One order outcome, shaped like a row of the orders table.

    Exit fills carry the closed `trade`; stop and target exits are reported as synthetic
    STOP_LOSS and LIMIT orders.
    """

    order_id: int
    symbol: str
    side: Side
    order_type: OrderType
    quantity: int
    status: str
    ts: datetime
    fill_price: Decimal | None = None
    slippage_bps: Decimal | None = None
    fees: FeeBreakdown | None = None
    reject_reason: str | None = None
    position_id: int | None = None
    trade: ClosedTrade | None = None
    exit_reason: ExitReason | None = None


@dataclass(frozen=True, slots=True)
class _PendingEntry:
    order_id: int
    order: EntryOrder


@dataclass(frozen=True, slots=True)
class _PendingExit:
    order_id: int
    position_id: int
    symbol: str
    exit_side: Side
    quantity: int
    reason: ExitReason


def _rejection(
    order_id: int,
    symbol: str,
    side: Side,
    order_type: OrderType,
    quantity: int,
    ts: datetime,
    reason: str,
    position_id: int | None = None,
) -> OrderEvent:
    return OrderEvent(
        order_id=order_id,
        symbol=symbol,
        side=side,
        order_type=order_type,
        quantity=quantity,
        status=STATUS_REJECTED,
        ts=ts,
        reject_reason=reason,
        position_id=position_id,
    )


def _position_to_dict(p: Position) -> dict[str, Any]:
    return {
        "id": p.id,
        "symbol": p.symbol,
        "side": p.side.value,
        "quantity": p.quantity,
        "entry_price": str(p.entry_price),
        "stop_loss": str(p.stop_loss),
        "target": str(p.target),
        "initial_stop_loss": str(p.initial_stop_loss),
        "strategy": p.strategy,
        "horizon": p.horizon.value,
        "opened_at": p.opened_at.isoformat(),
        "entry_fees_paise": p.entry_fees_paise,
    }


def _position_from_dict(d: Mapping[str, Any]) -> Position:
    return Position(
        id=int(d["id"]),
        symbol=d["symbol"],
        side=Side(d["side"]),
        quantity=int(d["quantity"]),
        entry_price=Decimal(d["entry_price"]),
        stop_loss=Decimal(d["stop_loss"]),
        target=Decimal(d["target"]),
        initial_stop_loss=Decimal(d["initial_stop_loss"]),
        strategy=d["strategy"],
        horizon=Horizon(d["horizon"]),
        opened_at=datetime.fromisoformat(d["opened_at"]),
        entry_fees_paise=int(d["entry_fees_paise"]),
    )


def _entry_to_dict(o: EntryOrder) -> dict[str, Any]:
    return {
        "symbol": o.symbol,
        "side": o.side.value,
        "quantity": o.quantity,
        "stop_loss": str(o.stop_loss),
        "target": str(o.target),
        "strategy": o.strategy,
        "horizon": o.horizon.value,
        "limit_price": None if o.limit_price is None else str(o.limit_price),
    }


def _entry_from_dict(d: Mapping[str, Any]) -> EntryOrder:
    limit = d["limit_price"]
    return EntryOrder(
        symbol=d["symbol"],
        side=Side(d["side"]),
        quantity=int(d["quantity"]),
        stop_loss=Decimal(d["stop_loss"]),
        target=Decimal(d["target"]),
        strategy=d["strategy"],
        horizon=Horizon(d["horizon"]),
        limit_price=None if limit is None else Decimal(limit),
    )


class PaperAccount:
    def __init__(
        self,
        profile_id: str,
        starting_capital_paise: int,
        *,
        fill_model: FillModel | None = None,
        fee_schedule: FeeSchedule | None = None,
        enforce_approval: bool = False,
        approval_secret: str | bytes | None = None,
    ) -> None:
        if starting_capital_paise <= 0:
            raise ValueError("starting capital must be positive")
        self.profile_id = profile_id
        self.starting_capital_paise = starting_capital_paise
        self.cash_paise = starting_capital_paise
        self.fill_model = fill_model or FillModel()
        self.fee_schedule = fee_schedule or DEFAULT_FEE_SCHEDULE
        self.enforce_approval = enforce_approval
        self.approval_secret = approval_secret
        self.positions: dict[int, Position] = {}
        self.realized_net_pnl_paise = 0
        self.total_fees_paise = 0
        self.peak_equity_paise = starting_capital_paise
        self.closed_trades: list[ClosedTrade] = []
        self._pending_entries: list[_PendingEntry] = []
        self._pending_exits: list[_PendingExit] = []
        self._last_close: dict[str, Decimal] = {}
        self._dp_charged: set[tuple[str, str]] = set()
        self._next_order_id = 1
        self._next_position_id = 1

    # ---- queueing -------------------------------------------------------------------------

    @property
    def pending_entry_count(self) -> int:
        return len(self._pending_entries)

    @property
    def pending_exit_count(self) -> int:
        return len(self._pending_exits)

    def pending_entry_order_ids(self) -> list[int]:
        return [p.order_id for p in self._pending_entries]

    def has_pending_exit(self, position_id: int) -> bool:
        return any(x.position_id == position_id for x in self._pending_exits)

    def submit_entry(
        self,
        order: EntryOrder,
        approval: Any | None = None,
        now: datetime | None = None,
    ) -> int:
        """Queue an entry; it executes on the next bar for its symbol. Returns the order id."""
        if self.enforce_approval:
            from app.risk.hmac import (
                DEFAULT_DEV_SECRET,
                InvalidRiskApprovalError,
                verify_approval,
            )

            effective_approval = approval or getattr(order, "approval", None)
            if effective_approval is None:
                raise InvalidRiskApprovalError("submit_entry requires a valid signed RiskApproval")
            sec = self.approval_secret or DEFAULT_DEV_SECRET
            verify_approval(effective_approval, sec, now=now)

        if order.quantity <= 0:
            raise ValueError("quantity must be positive")
        for price in (order.limit_price, order.stop_loss, order.target):
            if price is not None:
                turnover_paise(price, 1)  # rejects prices finer than one paisa
        order_id = self._take_order_id()
        self._pending_entries.append(_PendingEntry(order_id, order))
        return order_id

    def submit_approval(
        self,
        approval: Any,
        secret: str | bytes | None = None,
        now: datetime | None = None,
    ) -> int:
        """Submit an order authorized by a signed RiskApproval."""
        from app.risk.hmac import DEFAULT_DEV_SECRET, verify_approval

        sec = secret or self.approval_secret or DEFAULT_DEV_SECRET
        verify_approval(approval, sec, now=now)
        order = approval.to_order()
        return self.submit_entry(order, approval=approval, now=now)

    def request_exit(
        self, position_id: int, reason: ExitReason, quantity: int | None = None
    ) -> int:
        """Queue a market exit (whole position unless `quantity`); fills at the next bar open."""
        position = self.positions.get(position_id)
        if position is None:
            raise KeyError(f"no open position {position_id}")
        if quantity is None:
            quantity = position.quantity
        if not 0 < quantity <= position.quantity:
            raise ValueError(f"cannot exit {quantity} of {position.quantity} shares")
        order_id = self._take_order_id()
        self._pending_exits.append(
            _PendingExit(
                order_id=order_id,
                position_id=position_id,
                symbol=position.symbol,
                exit_side=position.side.opposite,
                quantity=quantity,
                reason=reason,
            )
        )
        return order_id

    def cancel_pending_entries(self, symbol: str | None = None) -> int:
        """Drop queued entries (all, or one symbol's). Returns how many were removed."""
        kept = [p for p in self._pending_entries if symbol is not None and p.order.symbol != symbol]
        removed = len(self._pending_entries) - len(kept)
        self._pending_entries = kept
        return removed

    def update_stop_loss(self, position_id: int, new_stop_loss: Decimal) -> bool:
        """Tighten stop loss for an open position (pure accounting).

        Only allows tightening:
        - For BUY: new_stop_loss > current stop_loss.
        - For SELL: new_stop_loss < current stop_loss.
        """
        pos = self.positions.get(position_id)
        if pos is None:
            return False
        if pos.side is Side.BUY and new_stop_loss > pos.stop_loss:
            self.positions[position_id] = replace(pos, stop_loss=new_stop_loss)
            return True
        if pos.side is Side.SELL and new_stop_loss < pos.stop_loss:
            self.positions[position_id] = replace(pos, stop_loss=new_stop_loss)
            return True
        return False

    # ---- bars -----------------------------------------------------------------------------

    def on_bar(self, symbol: str, bar: Bar) -> list[OrderEvent]:
        """Process one 1-minute bar for `symbol` and return what happened, in order."""
        events: list[OrderEvent] = []

        waiting_exits: list[_PendingExit] = []
        for request in self._pending_exits:
            if request.symbol != symbol:
                waiting_exits.append(request)
            else:
                events.append(self._execute_exit_request(request, bar))
        self._pending_exits = waiting_exits

        waiting_entries: list[_PendingEntry] = []
        limit_filled: set[int] = set()
        for pending in self._pending_entries:
            if pending.order.symbol != symbol:
                waiting_entries.append(pending)
                continue
            event = self._execute_entry(pending, bar)
            if event is None:
                waiting_entries.append(pending)
                continue
            events.append(event)
            if (
                event.status == STATUS_FILLED
                and pending.order.limit_price is not None
                and event.position_id is not None
            ):
                limit_filled.add(event.position_id)
        self._pending_entries = waiting_entries

        for position in list(self.positions.values()):
            if position.symbol != symbol or position.id in limit_filled:
                continue
            hit = evaluate_bracket(
                position.side, position.stop_loss, position.target, bar, self.fill_model
            )
            if hit is None:
                continue
            if hit.reason is ExitReason.STOP_LOSS:
                order_type = OrderType.STOP_LOSS
            else:
                order_type = OrderType.LIMIT
            events.append(
                self._close(position, position.quantity, hit.fill, bar, order_type, hit.reason)
            )

        self._last_close[symbol] = bar.close
        self.update_peak_equity()
        return events

    def update_peak_equity(self, marks: Mapping[str, Decimal] | None = None) -> int:
        eq = self.equity_paise(marks=marks)
        if eq > self.peak_equity_paise:
            self.peak_equity_paise = eq
        return self.peak_equity_paise

    # ---- valuation ------------------------------------------------------------------------

    def _mark(self, position: Position, marks: Mapping[str, Decimal] | None) -> Decimal:
        if marks is not None and position.symbol in marks:
            return marks[position.symbol]
        return self._last_close.get(position.symbol, position.entry_price)

    def equity_paise(self, marks: Mapping[str, Decimal] | None = None) -> int:
        """Cash plus the signed market value of open positions, at `marks` or the last closes."""
        return self.cash_paise + sum(
            market_value_paise(p, self._mark(p, marks)) for p in self.positions.values()
        )

    def unrealized_paise(self, marks: Mapping[str, Decimal] | None = None) -> int:
        """Gross unrealized P&L of open positions (entry fees are already out of cash)."""
        return sum(
            unrealized_pnl_paise(p, self._mark(p, marks)) for p in self.positions.values()
        )

    # ---- snapshot / restore ----

    def snapshot(self) -> dict[str, Any]:
        """JSON-safe copy of all account state. Fee and slippage settings are not included."""
        return {
            "version": SNAPSHOT_VERSION,
            "profile_id": self.profile_id,
            "starting_capital_paise": self.starting_capital_paise,
            "cash_paise": self.cash_paise,
            "realized_net_pnl_paise": self.realized_net_pnl_paise,
            "total_fees_paise": self.total_fees_paise,
            "next_order_id": self._next_order_id,
            "next_position_id": self._next_position_id,
            "positions": [_position_to_dict(p) for p in self.positions.values()],
            "pending_entries": [
                {"order_id": p.order_id, "order": _entry_to_dict(p.order)}
                for p in self._pending_entries
            ],
            "pending_exits": [
                {
                    "order_id": x.order_id,
                    "position_id": x.position_id,
                    "symbol": x.symbol,
                    "exit_side": x.exit_side.value,
                    "quantity": x.quantity,
                    "reason": x.reason.value,
                }
                for x in self._pending_exits
            ],
            "last_close": {symbol: str(price) for symbol, price in self._last_close.items()},
            "dp_charged": sorted([symbol, day] for symbol, day in self._dp_charged),
            "peak_equity_paise": self.peak_equity_paise,
            "closed_trades": [
                {
                    "position_id": t.position_id,
                    "symbol": t.symbol,
                    "side": t.side.value,
                    "quantity": t.quantity,
                    "entry_price": str(t.entry_price),
                    "exit_price": str(t.exit_price),
                    "opened_at": t.opened_at.isoformat(),
                    "closed_at": t.closed_at.isoformat(),
                    "strategy": t.strategy,
                    "horizon": t.horizon.value,
                    "exit_reason": t.exit_reason.value,
                    "gross_pnl_paise": t.gross_pnl_paise,
                    "fees_paise": t.fees_paise,
                    "net_pnl_paise": t.net_pnl_paise,
                    "r_multiple": str(t.r_multiple),
                }
                for t in self.closed_trades[-50:]
            ],
        }

    @classmethod
    def from_snapshot(
        cls,
        data: Mapping[str, Any],
        *,
        fill_model: FillModel | None = None,
        fee_schedule: FeeSchedule | None = None,
    ) -> Self:
        """Rebuild an account from `snapshot()` output; the caller supplies the settings."""
        if data.get("version") != SNAPSHOT_VERSION:
            raise ValueError(f"unsupported snapshot version {data.get('version')!r}")
        acct = cls(
            str(data["profile_id"]),
            int(data["starting_capital_paise"]),
            fill_model=fill_model,
            fee_schedule=fee_schedule,
        )
        acct.cash_paise = int(data["cash_paise"])
        acct.realized_net_pnl_paise = int(data["realized_net_pnl_paise"])
        acct.total_fees_paise = int(data["total_fees_paise"])
        acct.peak_equity_paise = int(
            data.get("peak_equity_paise", data["starting_capital_paise"])
        )
        acct._next_order_id = int(data["next_order_id"])
        acct._next_position_id = int(data["next_position_id"])
        acct.positions = {
            p.id: p for p in (_position_from_dict(d) for d in data["positions"])
        }
        acct._pending_entries = [
            _PendingEntry(int(d["order_id"]), _entry_from_dict(d["order"]))
            for d in data["pending_entries"]
        ]
        acct._pending_exits = [
            _PendingExit(
                order_id=int(d["order_id"]),
                position_id=int(d["position_id"]),
                symbol=d["symbol"],
                exit_side=Side(d["exit_side"]),
                quantity=int(d["quantity"]),
                reason=ExitReason(d["reason"]),
            )
            for d in data["pending_exits"]
        ]
        acct._last_close = {symbol: Decimal(price) for symbol, price in data["last_close"].items()}
        acct._dp_charged = {(symbol, day) for symbol, day in data["dp_charged"]}
        if "closed_trades" in data:
            acct.closed_trades = [
                ClosedTrade(
                    position_id=int(d.get("position_id", 0)),
                    symbol=d["symbol"],
                    side=Side(d.get("side", Side.BUY.value)),
                    quantity=int(d.get("quantity", 1)),
                    entry_price=Decimal(str(d.get("entry_price", "0"))),
                    exit_price=Decimal(str(d.get("exit_price", "0"))),
                    opened_at=datetime.fromisoformat(d["opened_at"]),
                    closed_at=datetime.fromisoformat(d["closed_at"]),
                    strategy=d["strategy"],
                    horizon=Horizon(d.get("horizon", Horizon.INTRADAY.value)),
                    exit_reason=ExitReason(
                        d.get("exit_reason", d.get("reason", ExitReason.TARGET_HIT.value))
                    ),
                    gross_pnl_paise=int(d.get("gross_pnl_paise", d["net_pnl_paise"])),
                    fees_paise=int(d.get("fees_paise", 0)),
                    net_pnl_paise=int(d["net_pnl_paise"]),
                    r_multiple=Decimal(str(d.get("r_multiple", "0"))),
                )
                for d in data["closed_trades"]
            ]
        return acct

    # ---- internals ------------------------------------------------------------------------

    def _take_order_id(self) -> int:
        order_id = self._next_order_id
        self._next_order_id += 1
        return order_id

    def _claim_dp_charge(self, position: Position, exit_side: Side, bar: Bar) -> bool:
        """True the first time a scrip is sold from a SWING position on an IST day."""
        if position.horizon is not Horizon.SWING or exit_side is not Side.SELL:
            return False
        key = (position.symbol, bar.ts.astimezone(IST).date().isoformat())
        if key in self._dp_charged:
            return False
        self._dp_charged.add(key)
        return True

    def _execute_entry(self, pending: _PendingEntry, bar: Bar) -> OrderEvent | None:
        order = pending.order
        if order.limit_price is None:
            fill = fill_market(order.side, bar, self.fill_model)
        else:
            maybe_fill = try_fill_limit(order.side, order.limit_price, bar, self.fill_model)
            if maybe_fill is None:
                return None  # limit not reached yet: keep waiting
            fill = maybe_fill

        def reject(reason: str) -> OrderEvent:
            return _rejection(
                pending.order_id,
                order.symbol,
                order.side,
                order.order_type,
                order.quantity,
                bar.ts,
                reason,
            )

        if any(
            p.symbol == order.symbol and p.horizon is order.horizon
            for p in self.positions.values()
        ):
            return reject("POSITION_EXISTS")
        turnover = turnover_paise(fill.price, order.quantity)
        fees = compute_fees(order.side, order.horizon, turnover, schedule=self.fee_schedule)
        if self.cash_paise < turnover + fees.total:
            return reject("INSUFFICIENT_CASH")
        try:
            position = open_position(
                position_id=self._next_position_id,
                symbol=order.symbol,
                side=order.side,
                quantity=order.quantity,
                entry_price=fill.price,
                stop_loss=order.stop_loss,
                target=order.target,
                strategy=order.strategy,
                horizon=order.horizon,
                opened_at=bar.ts,
                entry_fees_paise=fees.total,
            )
        except ValueError:
            return reject("INVALID_BRACKET")

        self._next_position_id += 1
        self.positions[position.id] = position
        if order.side is Side.BUY:
            self.cash_paise -= turnover + fees.total
        else:
            self.cash_paise += turnover - fees.total
        self.total_fees_paise += fees.total
        return OrderEvent(
            order_id=pending.order_id,
            symbol=order.symbol,
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            status=STATUS_FILLED,
            ts=bar.ts,
            fill_price=fill.price,
            slippage_bps=fill.slippage_bps,
            fees=fees,
            position_id=position.id,
        )

    def _execute_exit_request(self, request: _PendingExit, bar: Bar) -> OrderEvent:
        position = self.positions.get(request.position_id)
        if position is None:
            return _rejection(
                request.order_id,
                request.symbol,
                request.exit_side,
                OrderType.MARKET,
                request.quantity,
                bar.ts,
                "NO_POSITION",
                position_id=request.position_id,
            )
        quantity = min(request.quantity, position.quantity)
        fill = fill_market(request.exit_side, bar, self.fill_model)
        return self._close(
            position, quantity, fill, bar, OrderType.MARKET, request.reason, request.order_id
        )

    def _close(
        self,
        position: Position,
        quantity: int,
        fill: Fill,
        bar: Bar,
        order_type: OrderType,
        reason: ExitReason,
        order_id: int | None = None,
    ) -> OrderEvent:
        exit_side = position.side.opposite
        turnover = turnover_paise(fill.price, quantity)
        fees = compute_fees(
            exit_side,
            position.horizon,
            turnover,
            dp_charge_due=self._claim_dp_charge(position, exit_side, bar),
            schedule=self.fee_schedule,
        )
        trade, remaining = close_position(
            position,
            quantity=quantity,
            exit_price=fill.price,
            exit_fees_paise=fees.total,
            closed_at=bar.ts,
            reason=reason,
        )
        if exit_side is Side.SELL:
            self.cash_paise += turnover - fees.total
        else:
            self.cash_paise -= turnover + fees.total
        if remaining is None:
            del self.positions[position.id]
        else:
            self.positions[position.id] = remaining
        self.realized_net_pnl_paise += trade.net_pnl_paise
        self.total_fees_paise += fees.total
        self.closed_trades.append(trade)
        return OrderEvent(
            order_id=order_id if order_id is not None else self._take_order_id(),
            symbol=position.symbol,
            side=exit_side,
            order_type=order_type,
            quantity=quantity,
            status=STATUS_FILLED,
            ts=bar.ts,
            fill_price=fill.price,
            slippage_bps=fill.slippage_bps,
            fees=fees,
            position_id=position.id,
            trade=trade,
            exit_reason=reason,
        )