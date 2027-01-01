"""Authorized data you export or copy yourself.

Amazon Product Opportunity Explorer, eBay Product Research, Google Merchant
Center Market Insights, TikTok Shop Analytics and Google Trends are read from
CSV files in one normalized layout (see `python -m soven.market template`).
Nothing logs in to those services or scrapes them, and their own export
layouts are not parsed: copy the figures into the template.

    data/market/imports/<source>*.csv
"""

import csv
import os
from pathlib import Path

from soven.market.models import METRICS, Observation, now_utc
from soven.market.sources.base import Record, SourceAdapter, SourceResult
from soven.market.store import default_folder

COLUMNS = ("product_name", "category", "gtin", "asin", "ebay_epid", "metric", "value", "unit",
           "status", "period_start", "period_end", "market", "source_ref", "listing_id",
           "seller", "collected_at")

# What each source can legitimately report.
SOURCES = {
    "google_trends": ("search_interest",),
    "amazon_poe": METRICS,
    "ebay_research": METRICS,
    "merchant_center": tuple(m for m in METRICS if m != "units_sold"),
    "tiktok_shop": METRICS,
    "public_research": METRICS,
}


class ExportAdapter(SourceAdapter):
    access = "export"

    def __init__(self, name: str, folder=None):
        if name not in SOURCES:
            raise ValueError(f"unknown export source: {name}")
        self.name = name
        self.folder = Path(folder or os.getenv("SOVEN_MARKET_IMPORTS")
                           or default_folder() / "imports")

    def files(self) -> list:
        return sorted(self.folder.glob(f"{self.name}*.csv")) if self.folder.exists() else []

    def status(self):
        count = len(self.files())
        return bool(count), (f"{count} file(s)" if count
                             else f"add {self.name}*.csv to {self.folder}")

    def collect(self, query):
        result = SourceResult()
        for path in self.files():
            with open(path, newline="", encoding="utf-8-sig") as handle:
                for number, row in enumerate(csv.DictReader(handle), 2):
                    try:
                        record = self._record(row)
                    except (ValueError, KeyError) as error:
                        result.errors.append(f"{path.name} line {number}: {error}")
                        continue
                    if record.fields["market"].upper() != query.market.upper():
                        continue
                    if query.category and record.category.lower() != query.category.lower():
                        continue
                    result.records.append(record)
        return result

    def _record(self, row: dict) -> Record:
        row = {k: (v or "").strip() for k, v in row.items() if k}
        if not row.get("product_name"):
            raise ValueError("product_name is required")
        if row.get("metric") not in SOURCES[self.name]:
            raise ValueError(f"{self.name} cannot report {row.get('metric')!r}")
        fields = {k: row.get(k, "") for k in ("metric", "unit", "status", "period_start",
                                              "period_end", "market", "source_ref",
                                              "listing_id", "seller")}
        fields.update(source=self.name, value=float(row["value"].replace(",", "")),
                      collected_at=row.get("collected_at") or now_utc().isoformat(timespec="seconds"))
        Observation(product_key="check", **fields)     # validate before accepting
        identifiers = {k: row.get(k, "") for k in ("gtin", "asin", "ebay_epid")}
        return Record(row["product_name"], row.get("category", ""), identifiers, fields)
