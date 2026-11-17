import tomllib
from datetime import date
from pathlib import Path

from app.nse_holidays import HOLIDAYS

WRANGLER = Path(__file__).resolve().parents[2] / "infra" / "worker" / "wrangler.toml"
WORKER_SRC = WRANGLER.parent / "src" / "index.js"

# UTC = 08:55-16:00 IST, Mon-Fri (IST is UTC+05:30)
EXPECTED_CRONS = ["25-59 3 * * MON-FRI", "* 4-9 * * MON-FRI", "0-30 10 * * MON-FRI"]
BOT_URL = "https://project-vantage-production.up.railway.app"


def _config() -> dict:
    return tomllib.loads(WRANGLER.read_text(encoding="utf-8"))


def test_worker_holiday_list_matches_the_bot_calendar():
    raw = _config()["vars"]["HOLIDAYS"]
    worker_days = {date.fromisoformat(d.strip()) for d in raw.split(",") if d.strip()}
    assert worker_days == set(HOLIDAYS)


def test_worker_crons_cover_the_tick_window():
    assert _config()["triggers"]["crons"] == EXPECTED_CRONS


def test_worker_targets_the_railway_bot():
    target = _config()["vars"]["TARGET_URL"]
    assert target == BOT_URL
    assert not target.endswith("/")  # the Worker appends /api/v1/tick
    assert "REPLACE" not in target


def test_worker_waits_for_the_bar_to_settle_before_calling_tick():
    source = WORKER_SRC.read_text(encoding="utf-8")
    assert "SETTLE_MS = 40000" in source
    assert "await tick(env, event.scheduledTime)" in source  # not ctx.waitUntil: it caps at 30 s


def test_worker_settle_is_anchored_to_the_wall_clock_minute_not_the_cron_phase():
    # Cloudflare fires the crons at about :48 past the minute (17 Nov), so scheduledTime + 40 s
    # landed at about :28, inside Upstox's 17-32 s bar publishing range (D-032).
    source = WORKER_SRC.read_text(encoding="utf-8")
    assert "function settleTime(" in source
    assert "settleTime(scheduledTime) - Date.now()" in source
    assert "scheduledTime + SETTLE_MS" not in source
