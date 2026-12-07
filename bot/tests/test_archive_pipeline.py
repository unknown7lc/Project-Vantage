"""Unit tests for app.archive.pipeline."""

from datetime import date, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from app.archive.models import HistoricalBar
from app.archive.pipeline import HistoricalArchivePipeline
from app.market_clock import IST


def _sample_bar() -> HistoricalBar:
    return HistoricalBar(
        ts=datetime(2026, 11, 10, 9, 15, tzinfo=IST),
        open=Decimal("100.00"),
        high=Decimal("105.00"),
        low=Decimal("95.00"),
        close=Decimal("102.00"),
        volume=1000,
        oi=50,
    )


def test_pipeline_plan_backfill():
    pipeline = HistoricalArchivePipeline(client=None)
    plan = pipeline.plan_backfill(
        symbols=["RELIANCE", "TCS"],
        intervals=["1m", "1d"],
        from_date=date(2026, 1, 1),
        to_date=date(2026, 3, 31),  # 90 days
        universe={"RELIANCE": "KEY1", "TCS": "KEY2"},
    )
    assert plan["symbols_count"] == 2
    assert plan["intervals"] == ["1m", "1d"]
    # 1m has 28d chunk size -> 4 chunks per symbol * 2 symbols = 8 requests
    assert plan["requests_by_interval"]["1m"]["chunks_per_symbol"] == 4
    assert plan["requests_by_interval"]["1m"]["total_requests"] == 8
    # 1d has 365d chunk size -> 1 chunk per symbol * 2 symbols = 2 requests
    assert plan["requests_by_interval"]["1d"]["chunks_per_symbol"] == 1
    assert plan["requests_by_interval"]["1d"]["total_requests"] == 2
    assert plan["total_estimated_requests"] == 10


def test_pipeline_plan_backfill_today_has_no_completed_days():
    pipeline = HistoricalArchivePipeline(client=None)
    today = datetime.now(IST).date()
    plan = pipeline.plan_backfill(
        symbols=["RELIANCE"],
        intervals=["5m"],
        from_date=today,
        to_date=today,
    )
    assert plan["total_estimated_requests"] == 0
    assert plan["has_completed_days"] is False


def test_pipeline_plan_backfill_inverted_dates_raises():
    import pytest
    pipeline = HistoricalArchivePipeline(client=None)
    with pytest.raises(ValueError, match="cannot be after"):
        pipeline.plan_backfill(
            symbols=["RELIANCE"],
            intervals=["5m"],
            from_date=date(2026, 5, 10),
            to_date=date(2026, 5, 1),
        )


def test_pipeline_dry_run_does_not_call_client_or_write(tmp_path):
    mock_client = MagicMock()
    pipeline = HistoricalArchivePipeline(client=mock_client, archive_dir=tmp_path)

    result = pipeline.run_backfill(
        symbols=["RELIANCE"],
        intervals=["5m"],
        from_date=date(2026, 1, 1),
        to_date=date(2026, 1, 15),
        dry_run=True,
    )
    assert result["dry_run"] is True
    mock_client.fetch_symbol_history.assert_not_called()
    assert len(list(tmp_path.glob("*"))) == 0


def test_pipeline_active_backfill_and_manifest_generation(tmp_path):
    mock_client = MagicMock()
    mock_client.fetch_symbol_history.return_value = [_sample_bar()]

    pipeline = HistoricalArchivePipeline(client=mock_client, archive_dir=tmp_path)
    res = pipeline.run_backfill(
        symbols=["RELIANCE", "TCS"],
        intervals=["1d", "5m"],
        from_date=date(2026, 1, 1),
        to_date=date(2026, 1, 10),
        dry_run=False,
    )
    assert res["dry_run"] is False
    assert res["success_count"] == 4  # 2 symbols * 2 intervals
    assert res["failure_count"] == 0
    assert res["total_bars"] == 4
    assert (tmp_path / "manifest.json").exists()

    manifest = pipeline.get_manifest()
    assert manifest is not None
    assert manifest.total_bars == 4
    assert len(manifest.files) == 4

    # Verify integrity passes
    v = pipeline.verify_integrity()
    assert v["valid"] is True


def test_pipeline_error_isolation_on_symbol_failure(tmp_path):
    mock_client = MagicMock()

    def fetch_side_effect(sym, key, intv, from_d, to_d):
        if sym == "BAD_SYM":
            raise RuntimeError("Upstox connection timeout")
        return [_sample_bar()]

    mock_client.fetch_symbol_history.side_effect = fetch_side_effect

    pipeline = HistoricalArchivePipeline(client=mock_client, archive_dir=tmp_path)
    test_univ = {"RELIANCE": "KEY_REL", "BAD_SYM": "KEY_BAD"}

    res = pipeline.run_backfill(
        symbols=["RELIANCE", "BAD_SYM"],
        intervals=["5m"],
        from_date=date(2026, 1, 1),
        to_date=date(2026, 1, 10),
        dry_run=False,
        universe=test_univ,
    )

    assert res["success_count"] == 1
    assert res["failure_count"] == 1
    assert len(res["errors"]) == 1
    assert "BAD_SYM" in res["errors"][0]
    # RELIANCE was saved despite BAD_SYM failing
    assert (tmp_path / "5m" / "RELIANCE.parquet").exists()


def test_pipeline_run_backfill_no_completed_days_graceful(tmp_path):
    mock_client = MagicMock()
    pipeline = HistoricalArchivePipeline(client=mock_client, archive_dir=tmp_path)
    today = datetime.now(IST).date()
    res = pipeline.run_backfill(
        symbols=["RELIANCE"],
        intervals=["5m"],
        from_date=today,
        to_date=today,
        dry_run=False,
    )
    assert res["total_bars"] == 0
    assert len(res["errors"]) > 0
    assert "No completed trading days" in res["errors"][0]
    mock_client.fetch_symbol_history.assert_not_called()


def test_pipeline_run_backfill_float_years(tmp_path):
    mock_client = MagicMock()
    mock_client.fetch_symbol_history.return_value = [_sample_bar()]
    pipeline = HistoricalArchivePipeline(client=mock_client, archive_dir=tmp_path)
    res = pipeline.run_backfill(
        symbols=["RELIANCE"],
        intervals=["5m"],
        years=0.1,  # fractional year (e.g. ~36 days)
        dry_run=False,
    )
    assert res["success_count"] == 1
    assert res["total_bars"] == 1
