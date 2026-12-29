"""The desk folder: every handoff between the bots is a file in it."""

import csv
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import yaml

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class LimitsError(ValueError):
    """desk/risk.yaml is missing or doesn't make sense: don't trade."""


@dataclass(frozen=True)
class Limits:
    account_size: float
    risk_per_trade: float
    daily_loss_stop: float
    max_drawdown: float
    max_position: float
    max_exposure: float
    stop_atr: float
    cost_per_side: dict
    max_leads_per_night: int
    markets: dict

    def kind(self, market: str) -> str:
        for kind, names in self.markets.items():
            if market in names:
                return kind
        raise LimitsError(f"{market} is not in the markets list of risk.yaml")

    def cost(self, market: str) -> float:
        return self.cost_per_side[self.kind(market)]

    def all_markets(self) -> list:
        return [m for names in self.markets.values() for m in names]


def load_limits(path: Path) -> Limits:
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        limits = Limits(**raw)
        fractions = [limits.risk_per_trade, limits.daily_loss_stop, limits.max_drawdown,
                     limits.max_position, limits.max_exposure]
        good = (all(0 < f < 1 for f in fractions)
                and limits.risk_per_trade <= 0.05
                and limits.account_size > 0 and limits.stop_atr > 0
                and 1 <= limits.max_leads_per_night <= 10
                and set(limits.markets) <= {"crypto", "etf"}
                and all(0 <= limits.cost_per_side[k] < 0.1 for k in limits.markets))
    except (OSError, yaml.YAMLError, TypeError, KeyError) as error:
        raise LimitsError(f"can't read {path.name}: {error}") from error
    if not good:
        raise LimitsError(f"{path.name} has a value out of range")
    return limits


class Desk:
    """Reads and appends the desk's files. Nothing here rewrites a record."""

    def __init__(self, folder=None, now=None):
        self.folder = Path(folder or os.getenv("SOVEN_DESK") or PROJECT_ROOT / "desk")
        self.folder.mkdir(parents=True, exist_ok=True)
        self._now = now

    def now(self) -> datetime:
        return self._now or datetime.now(timezone.utc)

    def stamp(self) -> str:
        return self.now().strftime("%Y-%m-%dT%H:%M:%SZ")

    def limits(self) -> Limits:
        return load_limits(self.folder / "risk.yaml")

    # --- kill switch: code may write it, only a person removes it ---

    @property
    def kill_file(self) -> Path:
        return self.folder / "KILL"

    def killed(self) -> bool:
        return self.kill_file.exists()

    def kill(self, reason: str) -> None:
        if not self.killed():
            self.kill_file.write_text(f"{self.stamp()} {reason}\n", encoding="utf-8")

    # --- records ---

    def append(self, name: str, record: dict) -> dict:
        record = {"time": self.stamp(), **record}
        with (self.folder / name).open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, sort_keys=False) + "\n")
        return record

    def read(self, name: str) -> list:
        path = self.folder / name
        if not path.exists():
            return []
        return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]

    def append_csv(self, name: str, record: dict) -> None:
        path = self.folder / name
        record = {"time": self.stamp(), **record}
        new = not path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=list(record), lineterminator="\n")
            if new:
                writer.writeheader()
            writer.writerow(record)

    def read_csv(self, name: str) -> list:
        path = self.folder / name
        if not path.exists():
            return []
        with path.open(newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
