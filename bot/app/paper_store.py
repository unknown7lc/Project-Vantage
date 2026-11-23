"""WP-22b: Postgres persistence adapter for the schema-free PaperAccount core."""

from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.models import DecisionJournal, Order, PaperAccountState, Position, Trade, utcnow
from app.paper.account import EntryOrder, OrderEvent
from app.paper.common import ExitReason, OrderType, Side


class SubmittedEntryLike(Protocol):
    """Duck-typed protocol matching submitted entry records from the tick engine."""

    order_id: int
    order: EntryOrder


class ExitRequestLike(Protocol):
    """Duck-typed protocol matching queued exit request records from the tick engine."""

    order_id: int
    position_id: int
    symbol: str
    quantity: int
    reason: ExitReason


class ProfileTickResult(Protocol):
    """Duck-typed protocol matching app.engine.ports.ProfileTickResult."""

    events: Sequence[OrderEvent]
    submitted: Sequence[SubmittedEntryLike]
    exit_requests: Sequence[ExitRequestLike]
    cancelled_order_ids: Sequence[int]


def _key(profile_id: str, raw_id: int | str) -> str:
    """Prefix core integer IDs with profile_id for String(40) ledger primary keys."""
    return f"{profile_id}:{raw_id}"


def _enum_val(val: Any) -> str:
    return val.value if hasattr(val, "value") else str(val)


def _positions_by_id_from_state(state: dict[str, Any]) -> dict[int, dict[str, Any]]:
    account = state.get("account") or {}
    positions = account.get("positions") or []
    return {int(p["id"]): p for p in positions if "id" in p}


class PostgresAccountStore:
    """Transactional persistence adapter mapping PaperAccount state & events to PostgreSQL."""

    def __init__(self, session_factory: sessionmaker[Session]) -> None:
        self._session_factory = session_factory

    def load(self, profile_id: str) -> dict[str, Any] | None:
        """Return the opaque snapshot dict for `profile_id`, or None if not yet initialized."""
        with self._session_factory() as session:
            row = session.get(PaperAccountState, profile_id)
            if row is None:
                return None
            return dict(row.snapshot)

    def save(
        self,
        profile_id: str,
        state: dict[str, Any],
        result: ProfileTickResult,
    ) -> None:
        """Atomically persist the account snapshot and all tick ledger mutations."""
        with self._session_factory() as session, session.begin():
            self._upsert_state(session, profile_id, state)
            state_positions = _positions_by_id_from_state(state)
            for pos_id, pos_dict in state_positions.items():
                pos_key = _key(profile_id, pos_id)
                pos_row = session.get(Position, pos_key)
                if pos_row is not None and "stop_loss" in pos_dict:
                    pos_row.stop_loss = Decimal(str(pos_dict["stop_loss"]))

            for sub in getattr(result, "submitted", ()):
                self._insert_submitted_entry(session, profile_id, sub)

            for req in getattr(result, "exit_requests", ()):
                self._insert_exit_request(session, profile_id, req, state_positions)

            for oid in getattr(result, "cancelled_order_ids", ()):
                self._cancel_order(session, profile_id, oid)

            for ev in getattr(result, "events", ()):
                self._apply_event(session, profile_id, ev, state_positions)

            for dec in getattr(result, "decisions", ()):
                self._insert_decision(session, profile_id, dec)

    def _upsert_state(
        self, session: Session, profile_id: str, state: dict[str, Any]
    ) -> None:
        now = utcnow()
        row = session.get(PaperAccountState, profile_id)
        if row is None:
            session.add(
                PaperAccountState(profile_id=profile_id, snapshot=state, updated_at=now)
            )
        else:
            row.snapshot = state
            row.updated_at = now

    def _insert_submitted_entry(
        self, session: Session, profile_id: str, sub: Any
    ) -> None:
        order: EntryOrder = sub.order
        order_key = _key(profile_id, sub.order_id)
        if session.get(Order, order_key) is not None:
            return
        placed_at: datetime = getattr(sub, "placed_at", None) or utcnow()
        price = order.limit_price if order.limit_price is not None else Decimal("0.00")
        session.add(
            Order(
                id=order_key,
                profile_id=profile_id,
                symbol=order.symbol,
                side=_enum_val(order.side),
                order_type=_enum_val(order.order_type),
                quantity=order.quantity,
                price=price,
                status="PENDING",
                strategy=order.strategy,
                horizon=_enum_val(order.horizon),
                mode="PAPER",
                placed_at=placed_at,
            )
        )

    def _insert_exit_request(
        self,
        session: Session,
        profile_id: str,
        req: Any,
        state_positions: dict[int, dict[str, Any]],
    ) -> None:
        order_key = _key(profile_id, req.order_id)
        if session.get(Order, order_key) is not None:
            return

        pos_key = _key(profile_id, req.position_id)
        pos_row = session.get(Position, pos_key)
        pos_dict = state_positions.get(int(req.position_id), {})

        side = getattr(req, "exit_side", None) or getattr(req, "side", None)
        if side is None and pos_row is not None:
            side = Side(pos_row.side).opposite.value
        elif side is None and "side" in pos_dict:
            side = Side(pos_dict["side"]).opposite.value
        side_str = _enum_val(side or "SELL")

        strategy = (
            getattr(req, "strategy", None)
            or (pos_row.strategy if pos_row is not None else None)
            or pos_dict.get("strategy", "unknown")
        )
        horizon = (
            getattr(req, "horizon", None)
            or (pos_row.horizon if pos_row is not None else None)
            or pos_dict.get("horizon", "INTRADAY")
        )
        placed_at: datetime = (
            getattr(req, "placed_at", None)
            or getattr(req, "ts", None)
            or utcnow()
        )
        price = getattr(req, "price", None) or Decimal("0.00")

        session.add(
            Order(
                id=order_key,
                profile_id=profile_id,
                symbol=req.symbol,
                side=side_str,
                order_type="MARKET",
                quantity=req.quantity,
                price=price,
                status="PENDING",
                strategy=strategy,
                horizon=_enum_val(horizon),
                mode="PAPER",
                position_id=pos_key if pos_row is not None else None,
                placed_at=placed_at,
            )
        )

    def _cancel_order(self, session: Session, profile_id: str, oid: int | str) -> None:
        order = session.get(Order, _key(profile_id, oid))
        if order is not None and order.status == "PENDING":
            order.status = "CANCELLED"

    def _apply_event(
        self,
        session: Session,
        profile_id: str,
        ev: OrderEvent,
        state_positions: dict[int, dict[str, Any]],
    ) -> None:
        order_key = _key(profile_id, ev.order_id)
        pos_key = _key(profile_id, ev.position_id) if ev.position_id is not None else None
        fees_total = ev.fees.total if ev.fees is not None else 0

        if ev.trade is None and ev.status == "FILLED" and pos_key is not None:
            self._upsert_opened_position(session, profile_id, ev, pos_key, state_positions)

        order = session.get(Order, order_key)
        if order is not None:
            order.status = ev.status
            order.filled_at = ev.ts if ev.status == "FILLED" else None
            order.filled_price = ev.fill_price
            order.slippage_bps = ev.slippage_bps
            order.fees_paise = fees_total
            order.reject_reason = ev.reject_reason
            if ev.status == "FILLED" and ev.fill_price is not None:
                if order.order_type == "MARKET" or order.price == Decimal("0.00"):
                    order.price = ev.fill_price
            if pos_key is not None and session.get(Position, pos_key) is not None:
                order.position_id = pos_key
        else:
            # Synthetic STOP_LOSS or LIMIT exit (or unqueued event)
            strategy = ev.trade.strategy if ev.trade is not None else "unknown"
            horizon = _enum_val(ev.trade.horizon) if ev.trade is not None else "INTRADAY"
            price = self._resolve_event_price(session, ev, pos_key)
            trigger = price if ev.order_type == OrderType.STOP_LOSS else None
            session.add(
                Order(
                    id=order_key,
                    profile_id=profile_id,
                    symbol=ev.symbol,
                    side=_enum_val(ev.side),
                    order_type=_enum_val(ev.order_type),
                    quantity=ev.quantity,
                    price=price,
                    trigger_price=trigger,
                    status=ev.status,
                    strategy=strategy,
                    horizon=horizon,
                    mode="PAPER",
                    placed_at=ev.ts,
                    filled_at=ev.ts if ev.status == "FILLED" else None,
                    filled_price=ev.fill_price,
                    slippage_bps=ev.slippage_bps,
                    fees_paise=fees_total,
                    position_id=(
                        pos_key
                        if pos_key is not None and session.get(Position, pos_key) is not None
                        else None
                    ),
                    reject_reason=ev.reject_reason,
                )
            )

        if ev.trade is not None:
            self._record_closed_trade(session, profile_id, ev, pos_key)

    def _resolve_event_price(
        self, session: Session, ev: OrderEvent, pos_key: str | None
    ) -> Decimal:
        if ev.order_type == OrderType.STOP_LOSS and pos_key is not None:
            pos = session.get(Position, pos_key)
            if pos is not None:
                return pos.stop_loss
        if ev.order_type == OrderType.LIMIT and pos_key is not None:
            pos = session.get(Position, pos_key)
            if pos is not None:
                return pos.target
        return ev.fill_price if ev.fill_price is not None else Decimal("0.00")

    def _upsert_opened_position(
        self,
        session: Session,
        profile_id: str,
        ev: OrderEvent,
        pos_key: str,
        state_positions: dict[int, dict[str, Any]],
    ) -> None:
        if session.get(Position, pos_key) is not None:
            return
        pos_dict = state_positions.get(int(ev.position_id)) if ev.position_id is not None else None
        order = session.get(Order, _key(profile_id, ev.order_id))

        if pos_dict is not None:
            entry_price = Decimal(str(pos_dict["entry_price"]))
            stop_loss = Decimal(str(pos_dict["stop_loss"]))
            target = Decimal(str(pos_dict["target"]))
            strategy = str(pos_dict["strategy"])
            horizon = str(pos_dict["horizon"])
            qty = int(pos_dict["quantity"])
            opened_at = datetime.fromisoformat(pos_dict["opened_at"])
        else:
            entry_price = ev.fill_price or Decimal("0.00")
            stop_loss = entry_price
            target = entry_price
            strategy = order.strategy if order is not None else "unknown"
            horizon = order.horizon if order is not None else "INTRADAY"
            qty = ev.quantity
            opened_at = ev.ts

        session.add(
            Position(
                id=pos_key,
                profile_id=profile_id,
                symbol=ev.symbol,
                side=_enum_val(ev.side),
                quantity=qty,
                entry_price=entry_price,
                stop_loss=stop_loss,
                target=target,
                strategy=strategy,
                horizon=horizon,
                mode="PAPER",
                opened_at=opened_at,
            )
        )

    def _record_closed_trade(
        self,
        session: Session,
        profile_id: str,
        ev: OrderEvent,
        pos_key: str | None,
    ) -> None:
        trade = ev.trade
        assert trade is not None
        trade_key = _key(profile_id, ev.order_id)
        if session.get(Trade, trade_key) is None:
            session.add(
                Trade(
                    id=trade_key,
                    profile_id=profile_id,
                    position_id=_key(profile_id, trade.position_id),
                    symbol=trade.symbol,
                    side=_enum_val(trade.side),
                    quantity=trade.quantity,
                    entry_price=trade.entry_price,
                    exit_price=trade.exit_price,
                    realized_pnl_paise=trade.net_pnl_paise,
                    fees_paise=trade.fees_paise,
                    r_multiple=trade.r_multiple,
                    strategy=trade.strategy,
                    horizon=_enum_val(trade.horizon),
                    mode="PAPER",
                    exit_reason=_enum_val(trade.exit_reason),
                    opened_at=trade.opened_at,
                    closed_at=trade.closed_at,
                )
            )

        if pos_key is not None:
            pos = session.get(Position, pos_key)
            if pos is not None:
                remaining = pos.quantity - trade.quantity
                if remaining > 0:
                    pos.quantity = remaining
                else:
                    # Detach FK references on orders before deleting the closed position row
                    linked_orders = session.scalars(
                        select(Order).where(Order.position_id == pos_key)
                    )
                    for linked in linked_orders:
                        linked.position_id = None
                    session.flush()
                    session.delete(pos)

    def _insert_decision(
        self, session: Session, profile_id: str, dec: Any
    ) -> None:
        if session.get(DecisionJournal, dec.id) is not None:
            return
        session.add(
            DecisionJournal(
                id=dec.id,
                ts=dec.ts,
                symbol=dec.symbol,
                strategy=dec.strategy,
                action=dec.action,
                risk_gate_result=dec.risk_gate_result,
                confidence_score=dec.confidence_score,
                llm_reasoning=dec.llm_reasoning,
                profile_id=profile_id,
            )
        )
