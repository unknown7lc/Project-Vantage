"""In-memory ports for tests and the backtest harness (WP-80)."""

import json
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any

from app.engine.ports import ProfileTickResult
from app.paper.fills import Bar

ONE_MINUTE = timedelta(minutes=1)


class InMemoryBarSource:
    def __init__(self, bars: Iterable[tuple[str, Bar]] = ()) -> None:
        self._bars: list[tuple[str, Bar]] = []
        self.add(bars)

    def add(self, bars: Iterable[tuple[str, Bar]]) -> None:
        self._bars.extend(bars)
        self._bars.sort(key=lambda item: (item[1].ts, item[0]))

    def bars_between(self, after: datetime, upto: datetime) -> list[tuple[str, Bar]]:
        return [(s, b) for s, b in self._bars if after < b.ts and b.ts + ONE_MINUTE <= upto]


class InMemoryAccountStore:
    """Keeps states as JSON text, so anything that is not JSON-safe fails in tests."""

    def __init__(self) -> None:
        self.states: dict[str, dict[str, Any]] = {}
        self.results: list[ProfileTickResult] = []
        self.loads = 0

    def load(self, profile_id: str) -> dict[str, Any] | None:
        self.loads += 1
        state = self.states.get(profile_id)
        return None if state is None else json.loads(json.dumps(state))

    def save(self, profile_id: str, state: dict[str, Any], result: ProfileTickResult) -> None:
        self.states[profile_id] = json.loads(json.dumps(state))
        self.results.append(result)