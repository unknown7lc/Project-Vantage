import re

import pytest

from app.universe import NIFTY50
from app.universe_refresh import (
    EXPECTED_COUNT,
    UniverseFileError,
    diff_universe,
    format_diff,
    main,
    parse_constituents,
)

HEADER = "Company Name,Industry,Symbol,Series,ISIN Code"


def csv_text(universe, series="EQ"):
    rows = [HEADER]
    for symbol, key in universe.items():
        rows.append(f"{symbol} Ltd.,Industry,{symbol},{series},{key.removeprefix('NSE_EQ|')}")
    return "\n".join(rows) + "\n"


def lines_of(universe):
    return csv_text(universe).splitlines()


def test_the_current_universe_is_well_formed():
    assert len(NIFTY50) == EXPECTED_COUNT
    assert all(re.fullmatch(r"NSE_EQ\|IN[A-Z0-9]{9}\d", key) for key in NIFTY50.values())
    assert len(set(NIFTY50.values())) == EXPECTED_COUNT  # no ISIN twice


def test_the_current_universe_survives_a_round_trip_through_the_file_format():
    assert parse_constituents(csv_text(NIFTY50)) == NIFTY50


def test_a_bom_and_windows_line_endings_are_accepted():
    text = "\ufeff" + csv_text(NIFTY50).replace("\n", "\r\n")
    assert parse_constituents(text) == NIFTY50


def test_a_web_page_instead_of_the_file_is_rejected():
    with pytest.raises(UniverseFileError, match="missing column"):
        parse_constituents("<!DOCTYPE html><html><body>Access Denied</body></html>")
    with pytest.raises(UniverseFileError, match="missing column"):
        parse_constituents("")


def test_a_wrong_number_of_rows_is_rejected():
    short = dict(list(NIFTY50.items())[:-1])
    with pytest.raises(UniverseFileError, match="expected 50 constituents, found 49"):
        parse_constituents(csv_text(short))


def test_only_eq_series_and_valid_isins_are_accepted():
    with pytest.raises(UniverseFileError, match="series 'BE'"):
        parse_constituents(csv_text(NIFTY50, series="BE"))
    bad = dict(NIFTY50, TCS="NSE_EQ|XX0000000000")
    with pytest.raises(UniverseFileError, match="invalid ISIN"):
        parse_constituents(csv_text(bad))


def test_a_repeated_symbol_or_isin_is_rejected():
    rows = lines_of(NIFTY50)
    twice = "\n".join(rows + [rows[1]]) + "\n"
    with pytest.raises(UniverseFileError, match="duplicate symbol"):
        parse_constituents(twice)
    same_isin = dict(NIFTY50)
    same_isin["TCS"] = same_isin["INFY"]
    with pytest.raises(UniverseFileError, match="repeats the ISIN"):
        parse_constituents(csv_text(same_isin))


CURRENT = {
    "AAA": "NSE_EQ|INE000000001",
    "BBB": "NSE_EQ|INE000000002",
    "CCC": "NSE_EQ|INE000000003",
}


def test_no_difference():
    diff = diff_universe(CURRENT, dict(CURRENT))
    assert diff.is_empty
    assert "unchanged" in format_diff(diff, CURRENT)


def test_added_and_removed():
    new = {"BBB": CURRENT["BBB"], "CCC": CURRENT["CCC"], "EEE": "NSE_EQ|INE000000005"}
    diff = diff_universe(CURRENT, new)
    assert diff.removed == {"AAA": CURRENT["AAA"]}
    assert diff.added == {"EEE": "NSE_EQ|INE000000005"}
    assert diff.renamed == {} and diff.isin_changed == {}
    text = format_diff(diff, new)
    assert "REMOVED       AAA" in text
    assert "ADDED         EEE" in text
    assert '    "EEE": "NSE_EQ|INE000000005",' in text  # ready to paste
    assert "Nothing was changed" in text


def test_a_ticker_rename_is_not_a_removal_plus_an_add():
    new = {"AAA": CURRENT["AAA"], "BBB": CURRENT["BBB"], "DDD": CURRENT["CCC"]}
    diff = diff_universe(CURRENT, new)
    assert diff.renamed == {"CCC": "DDD"}
    assert diff.added == {} and diff.removed == {}
    assert "RENAMED       CCC -> DDD" in format_diff(diff, new)


def test_an_isin_change_under_the_same_symbol():
    new = dict(CURRENT, BBB="NSE_EQ|INE000000009")
    diff = diff_universe(CURRENT, new)
    assert diff.isin_changed == {"BBB": (CURRENT["BBB"], "NSE_EQ|INE000000009")}
    assert diff.added == {} and diff.removed == {}
    assert "ISIN CHANGED  BBB" in format_diff(diff, new)


def test_cli_reports_an_unchanged_universe(tmp_path, capsys):
    path = tmp_path / "ind_nifty50list.csv"
    path.write_text(csv_text(NIFTY50), encoding="utf-8")
    assert main(["--csv", str(path)]) == 0
    assert "unchanged" in capsys.readouterr().out


def test_cli_prints_the_diff_and_exits_1_when_the_index_changed(tmp_path, capsys):
    changed = dict(NIFTY50)
    del changed["TCS"]
    changed["NEWCO"] = "NSE_EQ|INE999Z01011"
    path = tmp_path / "ind_nifty50list.csv"
    path.write_text(csv_text(changed), encoding="utf-8")
    assert main(["--csv", str(path)]) == 1
    out = capsys.readouterr().out
    assert "REMOVED       TCS" in out
    assert "ADDED         NEWCO" in out


def test_cli_exits_2_on_a_bad_or_missing_file(tmp_path, capsys):
    bad = tmp_path / "bad.csv"
    bad.write_text("<html>Access Denied</html>", encoding="utf-8")
    assert main(["--csv", str(bad)]) == 2
    assert "cannot read the constituents" in capsys.readouterr().err
    assert main(["--csv", str(tmp_path / "missing.csv")]) == 2
