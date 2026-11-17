from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal

import pytest

from app.bars import aggregate_5m, aggregate_5m_by_symbol, bucket_start
from app.market_clock import IST
from app.paper.fills import Bar

DAY = date(2026, 11, 17)
ONE_MINUTE = timedelta(minutes=1)


def at(hh: int, mm: int) -> datetime:
    return datetime.combine(DAY, time(hh, mm), tzinfo=IST)


def minute_bars(hh: int, mm: int, count: int, base: int = 100) -> list[Bar]:
    """`count` consecutive 1-minute bars from hh:mm; bar i opens at base+i, volume 10*(i+1)."""
    return [
        Bar(
            ts=at(hh, mm) + ONE_MINUTE * i,
            open=Decimal(base + i),
            high=Decimal(base + i + 2),
            low=Decimal(base + i - 1),
            close=Decimal(base + i + 1),
            volume=10 * (i + 1),
        )
        for i in range(count)
    ]


def test_five_minutes_make_one_bar():
    out = aggregate_5m(minute_bars(9, 15, 5))
    assert out == [
        Bar(
            ts=at(9, 15),
            open=Decimal(100),
            high=Decimal(106),
            low=Decimal(99),
            close=Decimal(105),
            volume=150,
        )
    ]


def test_buckets_are_aligned_to_the_session_open():
    out = aggregate_5m(minute_bars(9, 15, 10))
    assert [b.ts for b in out] == [at(9, 15), at(9, 20)]
    assert [b.open for b in out] == [Decimal(100), Decimal(105)]


def test_bars_that_do_not_start_on_a_bucket_edge_do_not_make_a_bucket():
    # 09:17-09:21 straddles two buckets and completes neither
    assert aggregate_5m(minute_bars(9, 17, 5)) == []


def test_incomplete_bucket_is_dropped():
    assert aggregate_5m(minute_bars(9, 15, 4)) == []


def test_missing_minute_drops_only_its_own_bucket():
    bars = minute_bars(9, 15, 15)
    del bars[7]  # 09:22 missing, bucket 09:20 is incomplete
    out = aggregate_5m(bars)
    assert [b.ts for b in out] == [at(9, 15), at(9, 25)]


def test_bars_outside_the_session_are_ignored():
    bars = minute_bars(9, 10, 5) + minute_bars(15, 30, 5)
    assert aggregate_5m(bars) == []


def test_last_bucket_of_the_session_is_complete():
    out = aggregate_5m(minute_bars(15, 25, 5))
    assert [b.ts for b in out] == [at(15, 25)]


def test_full_session_gives_75_buckets_and_keeps_total_volume():
    bars = minute_bars(9, 15, 375)
    out = aggregate_5m(bars)
    assert len(out) == 75
    assert out[0].ts == at(9, 15)
    assert out[-1].ts == at(15, 25)
    assert sum(b.volume for b in out) == sum(b.volume for b in bars)


def test_input_order_does_not_matter():
    bars = minute_bars(9, 15, 10)
    assert aggregate_5m(reversed(bars)) == aggregate_5m(bars)


def test_identical_duplicate_is_collapsed():
    bars = minute_bars(9, 15, 5)
    assert aggregate_5m(bars + [bars[2]]) == aggregate_5m(bars)


def test_conflicting_duplicate_raises():
    bars = minute_bars(9, 15, 5)
    other = Bar(
        ts=bars[2].ts,
        open=Decimal(1),
        high=Decimal(1),
        low=Decimal(1),
        close=Decimal(1),
        volume=1,
    )
    with pytest.raises(ValueError, match="conflicting"):
        aggregate_5m(bars + [other])


def test_utc_input_is_bucketed_in_ist():
    bars = [
        Bar(b.ts.astimezone(UTC), b.open, b.high, b.low, b.close, b.volume)
        for b in minute_bars(9, 15, 5)
    ]
    out = aggregate_5m(bars)
    assert [b.ts for b in out] == [at(9, 15)]
    assert out[0].ts.utcoffset() == timedelta(hours=5, minutes=30)


def test_empty_input():
    assert aggregate_5m([]) == []
    assert aggregate_5m_by_symbol([]) == []


def test_bucket_start():
    assert bucket_start(at(9, 14)) is None
    assert bucket_start(at(9, 15)) == at(9, 15)
    assert bucket_start(at(9, 19)) == at(9, 15)
    assert bucket_start(at(9, 20)) == at(9, 20)
    assert bucket_start(at(15, 29)) == at(15, 25)
    assert bucket_start(at(15, 30)) is None


def test_by_symbol_aggregates_each_symbol_on_its_own():
    full = minute_bars(9, 15, 10)
    gappy = minute_bars(9, 15, 10, base=200)
    del gappy[1]  # bucket 09:15 of TCS is incomplete
    pairs = [("TCS", b) for b in gappy] + [("INFY", b) for b in full]
    out = aggregate_5m_by_symbol(pairs)
    assert [(s, b.ts) for s, b in out] == [
        ("INFY", at(9, 15)),
        ("INFY", at(9, 20)),
        ("TCS", at(9, 20)),
    ]


def test_by_symbol_is_sorted_by_time_then_symbol():
    pairs = [("TCS", b) for b in minute_bars(9, 15, 10)]
    pairs += [("INFY", b) for b in minute_bars(9, 15, 10)]
    out = aggregate_5m_by_symbol(pairs)
    assert [(s, b.ts) for s, b in out] == [
        ("INFY", at(9, 15)),
        ("TCS", at(9, 15)),
        ("INFY", at(9, 20)),
        ("TCS", at(9, 20)),
    ]
