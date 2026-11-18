"""Unit tests for scripts/archive_historical.py CLI."""

import subprocess
import sys
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from app.archive.models import HistoricalBar
from app.archive.storage import build_archive_manifest, save_bars_parquet
from app.market_clock import IST

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
PYTHON = sys.executable


def _run_cli(*args: str, env_vars: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    import os
    env = os.environ.copy()
    env["PYTHONPATH"] = str(REPO_ROOT / "bot") + os.pathsep + str(REPO_ROOT)
    if env_vars:
        env.update(env_vars)
    cmd = [PYTHON, "-m", "scripts.archive_historical", *args]
    return subprocess.run(cmd, cwd=REPO_ROOT, capture_output=True, text=True, env=env)  # noqa: S603


def test_cli_dry_run():
    res = _run_cli("--symbols", "RELIANCE,TCS", "--intervals", "1d,5m", "--dry-run")
    assert res.returncode == 0
    assert "HISTORICAL BACKFILL DRY-RUN PLAN" in res.stdout
    assert "RELIANCE" in res.stdout
    assert "Total estimated HTTP requests" in res.stdout


def test_cli_invalid_symbol():
    res = _run_cli("--symbols", "INVALID_STOCK", "--dry-run")
    assert res.returncode != 0
    assert "not in NIFTY 50 universe" in res.stderr


def test_cli_verify_valid(tmp_path):
    bar = HistoricalBar(
        ts=datetime(2026, 11, 10, 9, 15, tzinfo=IST),
        open=Decimal("100.00"),
        high=Decimal("105.00"),
        low=Decimal("95.00"),
        close=Decimal("102.00"),
        volume=1000,
    )
    save_bars_parquet("RELIANCE", "5m", [bar], tmp_path)
    build_archive_manifest(tmp_path)

    res = _run_cli("--archive-dir", str(tmp_path), "--verify")
    assert res.returncode == 0
    assert "VERIFICATION PASSED" in res.stdout or "VERIFICATION PASSED" in res.stderr


def test_cli_verify_corrupted(tmp_path):
    bar = HistoricalBar(
        ts=datetime(2026, 11, 10, 9, 15, tzinfo=IST),
        open=Decimal("100.00"),
        high=Decimal("105.00"),
        low=Decimal("95.00"),
        close=Decimal("102.00"),
        volume=1000,
    )
    p = save_bars_parquet("RELIANCE", "5m", [bar], tmp_path)
    build_archive_manifest(tmp_path)

    # Corrupt
    with open(p, "ab") as f:
        f.write(b"bad")

    res = _run_cli("--archive-dir", str(tmp_path), "--verify")
    assert res.returncode == 1
    assert "VERIFICATION FAILED" in res.stderr or "VERIFICATION FAILED" in res.stdout


def test_cli_missing_token_on_active_run():
    env = {"UPSTOX_ANALYTICS_TOKEN": ""}
    res = _run_cli("--symbols", "RELIANCE", "--intervals", "5m", env_vars=env)
    assert res.returncode == 1
    output = res.stderr + res.stdout
    assert "UPSTOX_ANALYTICS_TOKEN is not set" in output
