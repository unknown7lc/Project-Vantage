from app.engine.rss import FirstTick, format_tick_log, over_budget, read_rss_mb

SAMPLE = "Name:\tpython\nVmHWM:\t  204800 kB\nVmRSS:\t  153600 kB\nThreads:\t4\n"


def test_reads_current_and_peak_rss(tmp_path):
    path = tmp_path / "status"
    path.write_text(SAMPLE)
    assert read_rss_mb(path) == (150, 200)


def test_missing_file_or_bad_values_give_none(tmp_path):
    assert read_rss_mb(tmp_path / "nope") == (None, None)
    path = tmp_path / "status"
    path.write_text("VmRSS:\tlots kB\n")
    assert read_rss_mb(path) == (None, None)


def test_first_tick_is_cold_only_once():
    flag = FirstTick()
    assert flag.check() is True
    assert flag.check() is False


def test_log_line_and_budget():
    line = format_tick_log("OK", 412, 2, 150, 200, True)
    assert line == "tick ok ms=412 profiles=2 rss_mb=150 hwm_mb=200 cold=1"
    assert format_tick_log("SKIPPED", 3, 0, None, None, False).endswith("hwm_mb=na cold=0")
    assert over_budget(251)
    assert not over_budget(250)
    assert not over_budget(None)