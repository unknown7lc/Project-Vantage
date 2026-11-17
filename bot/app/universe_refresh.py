"""WP-21 item 4: manual NIFTY 50 universe refresh. Prints a diff and applies nothing.

Reads NSE's constituents file (ind_nifty50list.csv: company name, industry, symbol, series, ISIN)
and compares it with app/universe.py. Run it from bot/ whenever NSE announces an index review:

    python -m app.universe_refresh --csv D:\\path\\to\\ind_nifty50list.csv
    python -m app.universe_refresh                 (downloads the file from NSE instead)

Exit code 0: the universe is unchanged. 1: it differs (the diff is printed). 2: the file could
not be read or does not look like a NIFTY 50 list; nothing is compared in that case, so a bad
download can never look like fifty removals.

Nothing is written: a change to the universe changes what the bot trades, so a person edits
app/universe.py after reading the diff.
"""

import argparse
import csv
import io
import re
import socket
import sys
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.universe import NIFTY50

DEFAULT_URL = "https://nsearchives.nseindia.com/content/indices/ind_nifty50list.csv"
EXPECTED_COUNT = 50
KEY_PREFIX = "NSE_EQ|"
ISIN_PATTERN = re.compile(r"IN[A-Z0-9]{9}[0-9]")
REQUIRED_COLUMNS = ("Symbol", "Series", "ISIN Code")


class UniverseFileError(ValueError):
    """The constituents file is unreadable or does not look like a NIFTY 50 list."""


def parse_constituents(text: str) -> dict[str, str]:
    """Symbol -> Upstox instrument key (NSE_EQ|ISIN) from the text of NSE's CSV file."""
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    columns = {name.strip() for name in reader.fieldnames or [] if name}
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        raise UniverseFileError(f"missing column(s): {', '.join(missing)}")

    universe: dict[str, str] = {}
    symbol_of_isin: dict[str, str] = {}
    for line, raw in enumerate(reader, start=2):
        row = {k.strip(): (v or "").strip() for k, v in raw.items() if k}
        symbol, series, isin = row["Symbol"], row["Series"], row["ISIN Code"]
        if not symbol:
            raise UniverseFileError(f"line {line}: empty symbol")
        if series != "EQ":
            raise UniverseFileError(f"line {line}: {symbol} has series {series!r}, expected EQ")
        if not ISIN_PATTERN.fullmatch(isin):
            raise UniverseFileError(f"line {line}: {symbol} has an invalid ISIN {isin!r}")
        if symbol in universe:
            raise UniverseFileError(f"line {line}: duplicate symbol {symbol}")
        if isin in symbol_of_isin:
            first = symbol_of_isin[isin]
            raise UniverseFileError(f"line {line}: {symbol} repeats the ISIN of {first}")
        universe[symbol] = KEY_PREFIX + isin
        symbol_of_isin[isin] = symbol
    if len(universe) != EXPECTED_COUNT:
        raise UniverseFileError(f"expected {EXPECTED_COUNT} constituents, found {len(universe)}")
    return universe


@dataclass(frozen=True, slots=True)
class UniverseDiff:
    added: dict[str, str]  # symbol -> key, only in the new list
    removed: dict[str, str]  # symbol -> key, only in the current universe
    renamed: dict[str, str]  # old symbol -> new symbol, same ISIN
    isin_changed: dict[str, tuple[str, str]]  # symbol -> (current key, new key)

    @property
    def is_empty(self) -> bool:
        return not (self.added or self.removed or self.renamed or self.isin_changed)


def diff_universe(current: Mapping[str, str], new: Mapping[str, str]) -> UniverseDiff:
    """Compare by ISIN first, so a ticker rename is a rename and not a removal plus an add."""
    current_by_key = {key: symbol for symbol, key in current.items()}
    new_by_key = {key: symbol for symbol, key in new.items()}
    renamed = {
        current_by_key[key]: new_by_key[key]
        for key in current_by_key.keys() & new_by_key.keys()
        if current_by_key[key] != new_by_key[key]
    }
    isin_changed = {
        symbol: (current[symbol], new[symbol])
        for symbol in current.keys() & new.keys()
        if current[symbol] != new[symbol]
    }
    renamed_to = set(renamed.values())
    added = {s: k for s, k in new.items() if s not in current and s not in renamed_to}
    removed = {s: k for s, k in current.items() if s not in new and s not in renamed}
    return UniverseDiff(added, removed, renamed, isin_changed)


def _dict_line(symbol: str, key: str) -> str:
    return f'    "{symbol}": "{key}",'


def format_diff(diff: UniverseDiff, new: Mapping[str, str]) -> str:
    if diff.is_empty:
        return f"NIFTY 50 universe unchanged ({len(new)} symbols). Nothing to do."
    lines = ["NIFTY 50 universe differs from bot/app/universe.py:", ""]
    for symbol, key in sorted(diff.removed.items()):
        lines.append(f"  REMOVED       {symbol}  {key}")
    for symbol, key in sorted(diff.added.items()):
        lines.append(f"  ADDED         {symbol}  {key}")
    for old, name in sorted(diff.renamed.items()):
        lines.append(f"  RENAMED       {old} -> {name}  {new[name]}")
    for symbol, (old_key, new_key) in sorted(diff.isin_changed.items()):
        lines.append(f"  ISIN CHANGED  {symbol}  {old_key} -> {new_key}")
    lines += ["", "By hand in bot/app/universe.py:"]
    for symbol in sorted(diff.removed):
        lines.append(f'  delete the line for "{symbol}"')
    for old in sorted(diff.renamed):
        lines.append(f'  replace the line for "{old}" with:')
        lines.append("  " + _dict_line(diff.renamed[old], new[diff.renamed[old]]))
    for symbol in sorted(diff.isin_changed):
        lines.append(f'  replace the line for "{symbol}" with:')
        lines.append("  " + _dict_line(symbol, new[symbol]))
    if diff.added:
        lines.append("  add:")
        lines += ["  " + _dict_line(s, k) for s, k in sorted(diff.added.items())]
    lines += [
        "",
        "Nothing was changed. After editing: run the tests, and for each added symbol check",
        "that Upstox serves its 1-minute bars (scripts/spike_nifty50_check.py).",
    ]
    return "\n".join(lines)


def _force_ipv4() -> None:
    """Shaan's PC hangs on the IPv6 path; only the manual CLI download uses this."""
    original = socket.getaddrinfo

    def ipv4_only(host: Any, port: Any, family: int = 0, *args: Any, **kwargs: Any) -> Any:
        return original(host, port, socket.AF_INET, *args, **kwargs)

    socket.getaddrinfo = ipv4_only


def fetch_csv(url: str, timeout: float = 20) -> str:
    if not url.startswith("https://"):
        raise UniverseFileError("the download URL must be https")
    request = urllib.request.Request(  # noqa: S310 - https only, checked above
        url, headers={"User-Agent": "Mozilla/5.0 (compatible; Project-Vantage/1.0)"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
        return response.read().decode("utf-8-sig")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare NSE's NIFTY 50 list with universe.py")
    parser.add_argument("--csv", help="path of a downloaded ind_nifty50list.csv")
    parser.add_argument("--url", default=DEFAULT_URL, help="where to download it when no --csv")
    args = parser.parse_args(argv)
    try:
        if args.csv:
            text = Path(args.csv).read_text(encoding="utf-8-sig")
        else:
            _force_ipv4()
            text = fetch_csv(args.url)
        new = parse_constituents(text)
    except (OSError, UniverseFileError) as exc:
        print(f"cannot read the constituents: {exc}", file=sys.stderr)
        return 2
    diff = diff_universe(NIFTY50, new)
    print(format_diff(diff, new))
    return 0 if diff.is_empty else 1


if __name__ == "__main__":
    raise SystemExit(main())
