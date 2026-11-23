"""WP-12 tick function: gating, bar cursor, decisions, square-off, halt, failure isolation."""

from datetime import datetime
from decimal import Decimal

from app.engine.memory import InMemoryAccountStore, InMemoryBarSource
from app.engine.ports import ProfileSpec
from app.engine.tick import EngineSettings, run_tick
from app.market_clock import IST
from app.paper.account import EntryOrder
from app.paper.common import ExitReason, Horizon, Side
from app.paper.fills import Bar

CAPITAL = 100_000_000  # Rs 10 lakh in paise
SPEC = ProfileSpec("default", CAPITAL)
SETTINGS = EngineSettings()
BUY = EntryOrder("AAA", Side.BUY, 10, Decimal("95"), Decimal("110"), "test", Horizon.INTRADAY)


def at(hh, mm, ss=0, day=23):
    return datetime(2026, 11, day, hh, mm, ss, tzinfo=IST)  # 23 Nov 2026 is a Monday


def flat(hh, mm, price="100", symbol="AAA"):
    p = Decimal(price)
    return symbol, Bar(at(hh, mm), p, p, p, p, 1000)


class OneShot:
    """A strategy that queues its orders on the first call it is allowed to make."""

    def __init__(self, orders):
        self.orders = list(orders)
        self.calls = []

    def decide(self, now, profile, account, bars):
        self.calls.append(now)
        out, self.orders = self.orders, []
        return out


class FlakyStore(InMemoryAccountStore):
    def load(self, profile_id):
        if profile_id == "bad":
            raise RuntimeError("boom")
        return super().load(profile_id)


class BrokenSource:
    def bars_between(self, after, upto):
        raise RuntimeError("feed down")


def tick(now, store, source, strategy=None, halted=False, profiles=(SPEC,), universe=None):
    return run_tick(
        now, profiles=profiles, settings=SETTINGS, halted=halted,
        bars=source, store=store, strategy=strategy, universe=universe,
    )


def open_a_position(store, source, strategy):
    source.add([flat(10, m) for m in range(0, 6)])
    tick(at(10, 5, 10), store, source, strategy)  # decision mark: queues the BUY
    tick(at(10, 6, 10), store, source, strategy)  # bar 10:05 fills it
    assert len(store.states["default"]["account"]["positions"]) == 1


def test_outside_window_and_on_holiday_the_store_is_never_touched():
    store = InMemoryAccountStore()
    for now in (at(8, 54), at(16, 1), at(10, 0, day=24), at(10, 0, day=21)):
        result = tick(now, store, InMemoryBarSource())
        assert result.status == "SKIPPED"
    assert store.loads == 0
    assert store.states == {}


def test_first_tick_creates_and_saves_the_account():
    store = InMemoryAccountStore()
    result = tick(at(9, 0), store, InMemoryBarSource())
    assert result.status == "OK"
    saved = store.states["default"]
    assert saved["version"] == 1
    assert saved["last_bar_ts"] is None
    assert saved["account"]["cash_paise"] == CAPITAL


def test_bars_are_processed_once_and_only_when_complete():
    store, source = InMemoryAccountStore(), InMemoryBarSource()
    source.add([flat(10, 0), flat(10, 1), flat(10, 2)])
    tick(at(10, 2, 30), store, source)
    assert store.results[-1].bars_processed == 2  # the 10:02 bar is still forming
    assert store.states["default"]["last_bar_ts"] == at(10, 1).isoformat()
    tick(at(10, 3, 5), store, source)
    assert store.results[-1].bars_processed == 1
    tick(at(10, 3, 35), store, source)
    assert store.results[-1].bars_processed == 0


def test_five_minute_decisions_only_on_marks_and_not_before_the_open():
    store, source, strat = InMemoryAccountStore(), InMemoryBarSource(), OneShot([])
    tick(at(9, 5, 5), store, source, strat)
    tick(at(9, 10, 5), store, source, strat)
    assert strat.calls == []
    for m in range(1, 11):
        tick(at(10, m, 5), store, source, strat)
    assert [c.minute for c in strat.calls] == [5, 10]


def test_queued_entry_fills_on_the_next_bar_and_is_reported_for_the_ledger():
    store, source, strat = InMemoryAccountStore(), InMemoryBarSource(), OneShot([BUY])
    source.add([flat(10, m) for m in range(0, 6)])
    tick(at(10, 5, 10), store, source, strat)
    queued = store.results[-1]
    assert [s.order_id for s in queued.submitted] == [1]
    assert queued.events == []
    tick(at(10, 6, 10), store, source, strat)
    event = store.results[-1].events[0]
    assert event.status == "FILLED"
    assert event.ts == at(10, 5)
    assert event.fill_price == Decimal("100.05")  # 5 bps adverse slippage on the open


def test_square_off_requests_one_exit_then_fills_on_the_next_bar():
    store, source, strat = InMemoryAccountStore(), InMemoryBarSource(), OneShot([BUY])
    open_a_position(store, source, strat)
    tick(at(15, 10, 5), store, source, strat)
    assert [r.reason for r in store.results[-1].exit_requests] == [ExitReason.EOD_SQUAREOFF]
    tick(at(15, 10, 35), store, source, strat)
    assert store.results[-1].exit_requests == []  # already queued: not repeated
    source.add([flat(15, 10)])
    tick(at(15, 11, 5), store, source, strat)
    event = store.results[-1].events[0]
    assert event.exit_reason is ExitReason.EOD_SQUAREOFF
    assert event.trade is not None
    assert store.states["default"]["account"]["positions"] == []
    assert strat.calls == [at(10, 5, 10)]  # no decisions from square-off time on


def test_a_late_tick_still_squares_off():
    store, source, strat = InMemoryAccountStore(), InMemoryBarSource(), OneShot([BUY])
    open_a_position(store, source, strat)
    tick(at(15, 12, 5), store, source, strat)
    assert len(store.results[-1].exit_requests) == 1


def test_halt_cancels_pending_entries_and_blocks_new_ones():
    store, source, strat = InMemoryAccountStore(), InMemoryBarSource(), OneShot([BUY])
    source.add([flat(10, m) for m in range(0, 6)])
    tick(at(10, 5, 10), store, source, strat)  # queues order 1
    tick(at(10, 5, 40), store, source, strat, halted=True)
    assert store.results[-1].cancelled_order_ids == [1]
    assert strat.calls == [at(10, 5, 10)]  # the halted decision mark was not offered
    tick(at(10, 6, 10), store, source, strat)
    assert store.states["default"]["account"]["positions"] == []


def test_one_bad_profile_does_not_stop_the_others():
    store = FlakyStore()
    profiles = (ProfileSpec("bad", CAPITAL), SPEC)
    result = tick(at(10, 0, 5), store, InMemoryBarSource(), profiles=profiles)
    assert result.status == "FAILED"
    assert "bad" in result.errors
    assert "default" in store.states


def test_bar_fetch_failure_fails_the_tick_and_saves_nothing():
    store = InMemoryAccountStore()
    result = tick(at(10, 0, 5), store, BrokenSource())
    assert result.status == "FAILED"
    assert store.states == {}


def test_settings_fall_back_to_safe_defaults():
    ok = EngineSettings.from_config(
        squareoff_time="15:05", slippage_bps=2.5, decision_timeframe="1m"
    )
    assert (ok.squareoff_time.hour, ok.squareoff_time.minute) == (15, 5)
    assert ok.slippage_bps == Decimal("2.5")
    assert ok.decision_timeframe == "1m"
    for bad in ("15:20", "09:00", "junk", None, "25:99"):
        s = EngineSettings.from_config(squareoff_time=bad)
        assert (s.squareoff_time.hour, s.squareoff_time.minute) == (15, 10)
    assert EngineSettings.from_config(slippage_bps="abc").slippage_bps == Decimal("5")
    assert EngineSettings.from_config(slippage_bps=-1).slippage_bps == Decimal("5")
    assert EngineSettings.from_config(decision_timeframe="10m").decision_timeframe == "5m"

PAIR = frozenset({"AAA", "BBB"})


def late_bar_source():
    """AAA and BBB have 10:00; only AAA has 10:01 so far (BBB's 10:01 bar is late)."""
    return InMemoryBarSource([
        flat(10, 0), flat(10, 0, symbol="BBB"), flat(10, 1),
    ])


def test_a_late_bar_is_held_back_not_skipped_by_the_cursor():
    store, source = InMemoryAccountStore(), late_bar_source()
    tick(at(10, 2, 40), store, source, universe=PAIR)
    assert store.results[-1].bars_processed == 2  # 10:00 only; minute 10:01 is incomplete
    assert store.states["default"]["last_bar_ts"] == at(10, 0).isoformat()
    source.add([flat(10, 1, symbol="BBB")])  # the late bar arrives
    tick(at(10, 3, 40), store, source, universe=PAIR)
    assert store.results[-1].bars_processed == 2  # both 10:01 bars, nothing skipped
    assert store.states["default"]["last_bar_ts"] == at(10, 1).isoformat()


def test_without_a_universe_the_symbols_in_the_fetched_bars_are_expected():
    store, source = InMemoryAccountStore(), late_bar_source()
    tick(at(10, 2, 40), store, source)
    assert store.results[-1].bars_processed == 2
    assert store.states["default"]["last_bar_ts"] == at(10, 0).isoformat()


def test_a_gap_past_the_grace_period_is_accepted_and_logged(caplog):
    store, source = InMemoryAccountStore(), late_bar_source()
    with caplog.at_level("WARNING"):
        tick(at(10, 4, 10), store, source, universe=PAIR)
    assert store.results[-1].bars_processed == 3  # the engine is never stalled for long
    assert store.states["default"]["last_bar_ts"] == at(10, 1).isoformat()
    assert "bar gap at 10:01" in caplog.text
    assert "BBB" in caplog.text
    source.add([flat(10, 1, symbol="BBB")])  # too late now: before the cursor
    tick(at(10, 5, 10), store, source, universe=PAIR)
    assert store.results[-1].bars_processed == 0


def test_manage_open_positions_breakeven_trailing_and_stagnation():
    from datetime import UTC, datetime, timedelta
    from decimal import Decimal

    from app.engine.ports import ProfileTickResult
    from app.engine.tick import _manage_open_positions
    from app.paper.account import EntryOrder, PaperAccount
    from app.paper.common import ExitReason, Horizon, Side
    from app.paper.fills import Bar

    acct = PaperAccount("default", 10000000)
    now = datetime(2026, 11, 19, 10, 0, tzinfo=UTC)

    # Submit entry: Buy TCS @ 1000, Stop @ 980, Target @ 1040 (R = 20)
    acct.submit_entry(
        EntryOrder(
            symbol="TCS",
            side=Side.BUY,
            quantity=10,
            stop_loss=Decimal("980.00"),
            target=Decimal("1040.00"),
            strategy="trend_breakout",
            horizon=Horizon.INTRADAY,
        ),
        now=now,
    )
    # Fill entry at bar 10:00 (open=1000, close=1000)
    acct.on_bar(
        "TCS",
        Bar(
            ts=now,
            open=Decimal("1000.00"),
            high=Decimal("1005.00"),
            low=Decimal("998.00"),
            close=Decimal("1000.00"),
            volume=100,
        ),
    )
    pos = list(acct.positions.values())[0]
    assert pos.stop_loss == Decimal("980.00")

    # 1. Gain < +1.0R (Close = 1010, gain = 10 < 20): Stop stays 980
    acct.on_bar(
        "TCS",
        Bar(
            ts=now + timedelta(minutes=5),
            open=Decimal("1000.00"),
            high=Decimal("1012.00"),
            low=Decimal("1000.00"),
            close=Decimal("1010.00"),
            volume=100,
        ),
    )
    out = ProfileTickResult("default")
    _manage_open_positions(acct, now + timedelta(minutes=5), out)
    assert acct.positions[pos.id].stop_loss == Decimal("980.00")

    # 2. Gain >= +1.0R (Close = 22 >= 20): Break-even stop at 1000.05
    acct.on_bar(
        "TCS",
        Bar(
            ts=now + timedelta(minutes=10),
            open=Decimal("1010.00"),
            high=Decimal("1025.00"),
            low=Decimal("1010.00"),
            close=Decimal("1022.00"),
            volume=100,
        ),
    )
    _manage_open_positions(acct, now + timedelta(minutes=10), out)
    assert acct.positions[pos.id].stop_loss == pos.entry_price + Decimal("0.05")

    # 3. Gain >= +1.5R: Trailing stop locks in +0.75R
    acct.on_bar(
        "TCS",
        Bar(
            ts=now + timedelta(minutes=15),
            open=Decimal("1022.00"),
            high=Decimal("1035.00"),
            low=Decimal("1020.00"),
            close=Decimal("1032.00"),
            volume=100,
        ),
    )
    _manage_open_positions(acct, now + timedelta(minutes=15), out)
    r_dist = abs(pos.entry_price - pos.initial_stop_loss)
    expected_trail = (pos.entry_price + Decimal("0.75") * r_dist).quantize(Decimal("0.05"))
    assert acct.positions[pos.id].stop_loss == expected_trail

    # 4. Stagnation exit: Position held for >= 90 mins with flat progress
    acct.submit_entry(
        EntryOrder(
            symbol="INFY",
            side=Side.BUY,
            quantity=10,
            stop_loss=Decimal("980.00"),
            target=Decimal("1040.00"),
            strategy="trend_breakout",
            horizon=Horizon.INTRADAY,
        ),
        now=now,
    )
    acct.on_bar(
        "INFY",
        Bar(
            ts=now,
            open=Decimal("1000.00"),
            high=Decimal("1002.00"),
            low=Decimal("998.00"),
            close=Decimal("1001.00"),
            volume=100,
        ),
    )
    infy_pos = [p for p in acct.positions.values() if p.symbol == "INFY"][0]
    out2 = ProfileTickResult("default")
    _manage_open_positions(acct, now + timedelta(minutes=95), out2)
    assert len(out2.exit_requests) == 1
    assert out2.exit_requests[0].reason is ExitReason.TIME_STOP
    assert out2.exit_requests[0].position_id == infy_pos.id


def test_square_off_resilience_one_failing_position_does_not_abort_others():
    from unittest.mock import patch

    from app.engine.ports import ProfileTickResult
    from app.engine.tick import _square_off
    from app.paper.account import EntryOrder, PaperAccount
    from app.paper.common import ExitReason, Horizon, Side
    from app.paper.fills import Bar

    acct = PaperAccount("default", 10000000)
    now = at(10, 0)

    # Open two positions: AAA and BBB with distant target so target isn't hit
    for sym in ("AAA", "BBB"):
        acct.submit_entry(
            EntryOrder(sym, Side.BUY, 10, Decimal("90"), Decimal("140"), "test", Horizon.INTRADAY),
            now=now,
        )
        bar = Bar(now, Decimal("100"), Decimal("105"), Decimal("95"), Decimal("100"), 100)
        acct.on_bar(sym, bar)

    assert len(acct.positions) == 2
    pos_ids = list(acct.positions.keys())
    bad_id, good_id = pos_ids[0], pos_ids[1]

    original_request_exit = acct.request_exit

    def flaky_request_exit(position_id, reason):
        if position_id == bad_id:
            raise RuntimeError(f"boom on position {position_id}")
        return original_request_exit(position_id, reason)

    out = ProfileTickResult("default")
    with patch.object(acct, "request_exit", side_effect=flaky_request_exit):
        _square_off(acct, at(15, 10), out)

    # The good position was successfully queued despite the bad position failing
    assert len(out.exit_requests) == 1
    assert out.exit_requests[0].position_id == good_id
    assert out.exit_requests[0].reason is ExitReason.EOD_SQUAREOFF


def test_manage_open_positions_resilience_one_failing_position_does_not_abort_others():
    from unittest.mock import patch

    from app.engine.ports import ProfileTickResult
    from app.engine.tick import _manage_open_positions
    from app.paper.account import EntryOrder, PaperAccount
    from app.paper.common import Horizon, Side
    from app.paper.fills import Bar

    acct = PaperAccount("default", 10000000)
    now = at(10, 0)

    # Open two positions: AAA and BBB with distant target so target isn't hit
    for sym in ("AAA", "BBB"):
        acct.submit_entry(
            EntryOrder(sym, Side.BUY, 10, Decimal("90"), Decimal("140"), "test", Horizon.INTRADAY),
            now=now,
        )
        bar = Bar(now, Decimal("100"), Decimal("105"), Decimal("95"), Decimal("100"), 100)
        acct.on_bar(sym, bar)

    pos_ids = list(acct.positions.keys())
    bad_id, good_id = pos_ids[0], pos_ids[1]

    # Feed bars that generate gain >= 1.0R for both (R = 10, close = 111 -> gain = 11 >= 1.0R)
    gain_bar = Bar(at(10, 10), Decimal("100"), Decimal("112"), Decimal("100"), Decimal("111"), 100)
    for sym in ("AAA", "BBB"):
        acct.on_bar(sym, gain_bar)

    original_update = acct.update_stop_loss

    def flaky_update_stop_loss(position_id, stop_loss):
        if position_id == bad_id:
            raise RuntimeError(f"error updating position {position_id}")
        return original_update(position_id, stop_loss)

    out = ProfileTickResult("default")
    with patch.object(acct, "update_stop_loss", side_effect=flaky_update_stop_loss):
        _manage_open_positions(acct, at(10, 10), out)

    # Good position had its stop updated to breakeven (entry_price + 0.05)
    expected_be = acct.positions[good_id].entry_price + Decimal("0.05")
    assert acct.positions[good_id].stop_loss == expected_be


def test_stale_intraday_carryover_positions_force_squared_off_on_morning_wakeup():
    """Stale INTRADAY positions from prior days are queued for EOD_SQUAREOFF on morning ticks."""
    from unittest.mock import patch

    from app.engine.ports import ProfileTickResult
    from app.engine.tick import _clean_stale_intraday_positions
    from app.paper.account import EntryOrder, PaperAccount
    from app.paper.common import ExitReason, Horizon, Side
    from app.paper.fills import Bar

    store = InMemoryAccountStore()
    source = InMemoryBarSource()

    # Friday Nov 20 timestamps
    fri_open = at(14, 0, day=20)
    fri_bar = Bar(fri_open, Decimal("100"), Decimal("105"), Decimal("95"), Decimal("100"), 100)

    # 1. Create account with one stale INTRADAY position and one SWING position from Friday
    acct = PaperAccount("default", CAPITAL)

    # Stale INTRADAY position
    acct.submit_entry(
        EntryOrder(
            "STALE_INTRA", Side.BUY, 10, Decimal("80"), Decimal("150"), "test", Horizon.INTRADAY
        ),
        now=fri_open,
    )
    acct.on_bar("STALE_INTRA", fri_bar)

    # SWING position
    acct.submit_entry(
        EntryOrder(
            "HOLD_SWING", Side.BUY, 10, Decimal("80"), Decimal("150"), "test", Horizon.SWING
        ),
        now=fri_open,
    )
    acct.on_bar("HOLD_SWING", fri_bar)

    assert len(acct.positions) == 2
    pos_map = {p.symbol: p for p in acct.positions.values()}
    stale_intra_id = pos_map["STALE_INTRA"].id
    hold_swing_id = pos_map["HOLD_SWING"].id

    # Save state to store
    store.states["default"] = {
        "version": 1,
        "last_bar_ts": fri_open.isoformat(),
        "account": acct.snapshot(),
    }

    # Monday morning tick at 09:15:30 (before regular market bars settle)
    mon_morning = at(9, 15, 30, day=23)
    res = tick(mon_morning, store, source)
    assert res.status == "OK"

    prof_res = res.profiles[0]
    # Stale INTRADAY position must be queued for EOD_SQUAREOFF
    assert len(prof_res.exit_requests) == 1
    assert prof_res.exit_requests[0].position_id == stale_intra_id
    assert prof_res.exit_requests[0].reason is ExitReason.EOD_SQUAREOFF
    assert prof_res.exit_requests[0].symbol == "STALE_INTRA"

    # SWING position was untouched
    saved_acct = PaperAccount.from_snapshot(store.states["default"]["account"])
    assert hold_swing_id in saved_acct.positions
    assert not saved_acct.has_pending_exit(hold_swing_id)

    # Now Monday 09:16 bar arrives for STALE_INTRA: it must fill and close the stale position!
    mon_bar = Bar(
        at(9, 15, day=23), Decimal("102"), Decimal("103"), Decimal("101"), Decimal("102"), 500
    )
    source.add([("STALE_INTRA", mon_bar)])
    res2 = tick(at(9, 16, 5, day=23), store, source)
    assert res2.status == "OK"

    saved_acct2 = PaperAccount.from_snapshot(store.states["default"]["account"])
    assert stale_intra_id not in saved_acct2.positions
    assert len(saved_acct2.closed_trades) == 1
    closed = saved_acct2.closed_trades[0]
    assert closed.symbol == "STALE_INTRA"
    assert closed.exit_reason is ExitReason.EOD_SQUAREOFF

    # SWING position still remains open
    assert hold_swing_id in saved_acct2.positions

    # Same-day intraday position opened Monday 09:20 is NOT touched
    mon_intra = at(9, 20, day=23)
    saved_acct2.submit_entry(
        EntryOrder(
            "TODAY_INTRA", Side.BUY, 5, Decimal("90"), Decimal("120"), "test", Horizon.INTRADAY
        ),
        now=mon_intra,
    )
    bar_20 = Bar(mon_intra, Decimal("100"), Decimal("105"), Decimal("95"), Decimal("100"), 100)
    saved_acct2.on_bar("TODAY_INTRA", bar_20)

    out_today = ProfileTickResult("default")
    _clean_stale_intraday_positions(saved_acct2, at(9, 25, day=23), out_today)
    assert len(out_today.exit_requests) == 0

    # Test error resilience: one failing exit request does not abort other stale positions
    acct_multi = PaperAccount("default", CAPITAL)
    for sym in ("STALE_1", "STALE_2"):
        acct_multi.submit_entry(
            EntryOrder(sym, Side.BUY, 10, Decimal("80"), Decimal("150"), "test", Horizon.INTRADAY),
            now=fri_open,
        )
        acct_multi.on_bar(sym, fri_bar)

    multi_ids = list(acct_multi.positions.keys())
    bad_id, good_id = multi_ids[0], multi_ids[1]

    original_req = acct_multi.request_exit

    def flaky_req(pos_id, reason):
        if pos_id == bad_id:
            raise RuntimeError(f"error on {pos_id}")
        return original_req(pos_id, reason)

    out_resilient = ProfileTickResult("default")
    with patch.object(acct_multi, "request_exit", side_effect=flaky_req):
        _clean_stale_intraday_positions(acct_multi, mon_morning, out_resilient)

    assert len(out_resilient.exit_requests) == 1
    assert out_resilient.exit_requests[0].position_id == good_id


def test_compute_session_pnl_and_stale_position_naive_timestamp_resilience():
    """compute_session_pnl and _clean_stale_intraday_positions handle naive timestamps safely."""
    from app.engine.ports import ProfileTickResult
    from app.engine.tick import _clean_stale_intraday_positions, compute_session_pnl
    from app.paper.account import EntryOrder, PaperAccount
    from app.paper.common import ExitReason, Horizon, Side
    from app.paper.fills import Bar

    mon_morning = at(9, 15, day=23)

    acct = PaperAccount("default", CAPITAL)
    # Synthetic trade with naive closed_at
    dict_trade_today = {
        "symbol": "INFY",
        "closed_at": datetime(2026, 11, 23, 4, 0),  # naive UTC 04:00 (09:30 IST)
        "net_pnl_paise": 1500_00,
    }
    acct.closed_trades = [dict_trade_today]

    realized, sod = compute_session_pnl(acct, mon_morning)
    assert realized == 1500_00
    assert sod == CAPITAL - 1500_00

    # Position opened with naive opened_at on prior day
    naive_fri = datetime(2026, 11, 20, 9, 30)  # naive Friday
    acct.submit_entry(
        EntryOrder(
            "STALE_NAIVE", Side.BUY, 10, Decimal("80"), Decimal("150"), "test", Horizon.INTRADAY
        ),
        now=at(14, 0, day=20),
    )
    acct.on_bar(
        "STALE_NAIVE",
        Bar(at(14, 0, day=20), Decimal("100"), Decimal("105"), Decimal("95"), Decimal("100"), 100),
    )
    # Manually replace opened_at with naive datetime to test fallback robustness
    pos = acct.positions[list(acct.positions.keys())[0]]
    from dataclasses import replace
    acct.positions[pos.id] = replace(pos, opened_at=naive_fri)

    out = ProfileTickResult("default")
    _clean_stale_intraday_positions(acct, mon_morning, out)
    assert len(out.exit_requests) == 1
    assert out.exit_requests[0].symbol == "STALE_NAIVE"
    assert out.exit_requests[0].reason is ExitReason.EOD_SQUAREOFF


