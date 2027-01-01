"""Persistent storage: plain JSON files, like the rest of SOVEN's stats.

The default folder is data/market (ignored by git), because imported seller
data may be private or restricted from redistribution. Set SOVEN_MARKET_DIR
to keep results somewhere else.
"""

import json
import os
from pathlib import Path

from soven.logger import logger
from soven.market.identity import Catalog
from soven.market.models import Observation, Product

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


def default_folder() -> Path:
    return Path(os.getenv("SOVEN_MARKET_DIR") or PROJECT_ROOT / "data" / "market")


class MarketStore:

    def __init__(self, folder=None):
        self.folder = Path(folder or default_folder())
        self.folder.mkdir(parents=True, exist_ok=True)

    def _lines(self, name: str) -> list:
        path = self.folder / name
        if not path.exists():
            return []
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                rows.append(json.loads(line))
            except ValueError:
                logger.warning(f"market store: skipped unreadable line {number} of {name}")
        return rows

    def append(self, name: str, rows: list) -> None:
        with open(self.folder / name, "a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _write(self, name: str, text: str) -> None:
        temporary = self.folder / (name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(self.folder / name)

    def load_catalog(self) -> Catalog:
        path = self.folder / "products.json"
        rows = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
        return Catalog([Product(**row) for row in rows])

    def save_catalog(self, catalog: Catalog) -> None:
        self._write("products.json", json.dumps(
            [p.to_dict() for p in catalog.products.values()], indent=1, ensure_ascii=False))

    def add_observations(self, observations: list) -> int:
        """Save new or revised measurements. Returns how many were written."""

        known = {o.id: o for o in self.observations()}
        fresh = []
        for item in observations:
            old = known.get(item.id)
            if old is None or (old.value, old.status) != (item.value, item.status):
                known[item.id] = item
                fresh.append(item.to_dict())
        self.append("observations.jsonl", fresh)
        return len(fresh)

    def observations(self, product_key: str | None = None) -> list:
        """The latest version of every measurement."""

        latest = {}
        for row in self._lines("observations.jsonl"):
            item = Observation.from_dict(row)
            latest[item.id] = item
        return [o for o in latest.values() if product_key in (None, o.product_key)]

    def save_session(self, session: dict) -> None:
        self.append("sessions.jsonl", [session])

    def sessions(self) -> list:
        return self._lines("sessions.jsonl")

    def save_scores(self, rows: list) -> None:
        self.append("scores.jsonl", rows)

    def scores(self) -> list:
        return self._lines("scores.jsonl")

    def save_report(self, name: str, markdown: str, data: dict) -> Path:
        self._write(f"{name}.md", markdown)
        self._write(f"{name}.json", json.dumps(data, indent=1, ensure_ascii=False))
        return self.folder / f"{name}.md"
