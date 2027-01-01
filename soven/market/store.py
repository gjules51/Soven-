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


# Figures from these are licensed or private: never written to the results folder.
LICENSED = ("amazon_poe", "ebay_research", "google_trends", "merchant_center",
            "tiktok_shop", "public_research",
            "amazon_public", "retailer", "keepa", "dataforseo")


def private_folder() -> Path:
    return Path(os.getenv("SOVEN_MARKET_PRIVATE_DIR") or PROJECT_ROOT / "data" / "market-private")


def default_folder() -> Path:
    return Path(os.getenv("SOVEN_MARKET_DIR") or PROJECT_ROOT / "data" / "market")


class MarketStore:

    def __init__(self, folder=None, private=None):
        self.folder = Path(folder or default_folder())
        # a folder given explicitly (tests) keeps its private files beside it
        self.private = Path(private or (Path(folder) / "private" if folder
                                        else private_folder()))
        self.folder.mkdir(parents=True, exist_ok=True)
        self.licensed = False     # set once licensed figures are in use

    def _lines(self, name: str, folder=None) -> list:
        path = (folder or self.folder) / name
        if not path.exists():
            return []
        rows = []
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                rows.append(json.loads(line))
            except ValueError:
                logger.warning(f"market store: skipped unreadable line {number} of {name}")
        return rows

    def append(self, name: str, rows: list, folder=None) -> None:
        folder = folder or self.folder
        folder.mkdir(parents=True, exist_ok=True)
        with open(folder / name, "a", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")

    def _write(self, name: str, text: str, folder=None) -> None:
        folder = folder or self.folder
        folder.mkdir(parents=True, exist_ok=True)
        temporary = folder / (name + ".tmp")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(folder / name)

    def _output(self) -> Path:
        """Scores and reports built on licensed figures stay private too."""

        return self.private if self.licensed else self.folder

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
                fresh.append(item)
        for folder, licensed in ((self.folder, False), (self.private, True)):
            rows = [o.to_dict() for o in fresh
                    if ((o.origin or o.source) in LICENSED or o.source in LICENSED) == licensed]
            if rows:
                self.append("observations.jsonl", rows, folder)
        return len(fresh)

    def observations(self, product_key: str | None = None) -> list:
        """The latest version of every measurement."""

        latest = {}
        private = self._lines("observations.jsonl", self.private)
        self.licensed = self.licensed or bool(private)
        for row in self._lines("observations.jsonl") + private:
            item = Observation.from_dict(row)
            latest[item.id] = item
        return [o for o in latest.values() if product_key in (None, o.product_key)]

    def save_session(self, session: dict) -> None:
        self.append("sessions.jsonl", [session])

    def sessions(self) -> list:
        return self._lines("sessions.jsonl")

    def save_scores(self, rows: list) -> None:
        self.append("scores.jsonl", rows, self._output())

    def scores(self) -> list:
        return self._lines("scores.jsonl") + self._lines("scores.jsonl", self.private)

    def save_report(self, name: str, markdown: str, data: dict) -> Path:
        folder = self._output()
        self._write(f"{name}.md", markdown, folder)
        self._write(f"{name}.json", json.dumps(data, indent=1, ensure_ascii=False), folder)
        return folder / f"{name}.md"
