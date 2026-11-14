import tomllib
from datetime import date
from pathlib import Path

from app.nse_holidays import HOLIDAYS

WRANGLER = Path(__file__).resolve().parents[2] / "infra" / "worker" / "wrangler.toml"


def test_worker_holiday_list_matches_the_bot_calendar():
    config = tomllib.loads(WRANGLER.read_text(encoding="utf-8"))
    raw = config["vars"]["HOLIDAYS"]
    worker_days = {date.fromisoformat(d.strip()) for d in raw.split(",") if d.strip()}
    assert worker_days == set(HOLIDAYS)


def test_worker_cron_is_empty_until_the_bot_is_deployed():
    config = tomllib.loads(WRANGLER.read_text(encoding="utf-8"))
    assert config["triggers"]["crons"] == []