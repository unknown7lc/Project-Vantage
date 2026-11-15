"""WP-12 x WP-22b: the real tick engine writing through PostgresAccountStore."""

from datetime import datetime
from decimal import Decimal

from app.engine.memory import InMemoryBarSource
from app.engine.ports import ProfileSpec
from app.engine.tick import EngineSettings, run_tick
from app.market_clock import IST
from app.models import Order, Position, Trade
from app.paper.account import EntryOrder
from app.paper.common import Horizon, Side
from app.paper.fills import Bar
from app.paper_store import PostgresAccountStore


class _BuyReliance:
    def decide(self, now, profile, account, bars):
        return [
            EntryOrder(
                symbol="RELIANCE",
                side=Side.BUY,
                quantity=10,
                stop_loss=Decimal("2400.00"),
                target=Decimal("2600.00"),
                strategy="test",
                horizon=Horizon.INTRADAY,
            )
        ]


def _bar(hh, mm, o, h, low, c):
    return Bar(
        ts=datetime(2026, 11, 23, hh, mm, tzinfo=IST),
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=100_000,
    )


def test_entry_square_off_and_close_through_the_postgres_store(session_factory):
    store = PostgresAccountStore(session_factory)
    bars = InMemoryBarSource()
    specs = [ProfileSpec("default", 10_000_000)]

    def tick(hh, mm, strategy=None):
        result = run_tick(
            datetime(2026, 11, 23, hh, mm, tzinfo=IST),
            profiles=specs,
            settings=EngineSettings(),
            halted=False,
            bars=bars,
            store=store,
            strategy=strategy,
        )
        assert result.errors == {}
        assert result.status == "OK"

    tick(10, 0, _BuyReliance())
    with session_factory() as s:
        assert s.get(Order, "default:1").status == "PENDING"

    bars.add([("RELIANCE", _bar(10, 1, "2500.00", "2510.00", "2495.00", "2505.00"))])
    tick(10, 2)
    with session_factory() as s:
        assert s.get(Order, "default:1").status == "FILLED"
        assert s.get(Position, "default:1").quantity == 10

    tick(15, 11)  # square-off time: the exit is queued and saved as a PENDING order
    with session_factory() as s:
        exit_order = s.get(Order, "default:2")
        assert exit_order.status == "PENDING"
        assert (exit_order.side, exit_order.symbol, exit_order.quantity) == (
            "SELL",
            "RELIANCE",
            10,
        )
        assert exit_order.position_id == "default:1"

    bars.add([("RELIANCE", _bar(15, 12, "2520.00", "2525.00", "2518.00", "2522.00"))])
    tick(15, 13)
    with session_factory() as s:
        assert s.get(Order, "default:2").status == "FILLED"
        assert s.get(Trade, "default:2").exit_reason == "EOD_SQUAREOFF"
        assert s.get(Position, "default:1") is None