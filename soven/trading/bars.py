"""Price bars and CSV loading."""

import csv
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


@dataclass(frozen=True)
class Bar:
    time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float

    @property
    def day(self):
        return self.time.date()


def _pick(row: dict, *names: str) -> str:
    lowered = {key.strip().lower(): value for key, value in row.items() if key}
    for name in names:
        if name in lowered and lowered[name] not in (None, ""):
            return lowered[name]
    raise KeyError(f"CSV is missing a column named one of: {', '.join(names)}")


def load_csv(path: str | Path) -> list[Bar]:
    """Load intraday bars from a CSV with time/open/high/low/close/volume columns.

    Works with most broker and data-vendor exports (column names are matched
    case-insensitively; 'timestamp', 'datetime' and 'date' are accepted for time).
    """
    bars = []
    with open(path, newline="") as handle:
        for row in csv.DictReader(handle):
            raw_time = _pick(row, "time", "timestamp", "datetime", "date")
            bars.append(
                Bar(
                    time=datetime.fromisoformat(raw_time.strip().replace("Z", "+00:00")),
                    open=float(_pick(row, "open", "o")),
                    high=float(_pick(row, "high", "h")),
                    low=float(_pick(row, "low", "l")),
                    close=float(_pick(row, "close", "c")),
                    volume=float(_pick(row, "volume", "v")),
                )
            )
    bars.sort(key=lambda bar: bar.time)
    return bars


def by_day(bars: list[Bar]) -> list[list[Bar]]:
    """Split bars into trading sessions (one list per calendar day)."""
    sessions: dict = {}
    for bar in bars:
        sessions.setdefault(bar.day, []).append(bar)
    return [sessions[day] for day in sorted(sessions)]
