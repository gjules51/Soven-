"""Authorized data you export or copy yourself.

Amazon Product Opportunity Explorer, eBay Product Research, Google Merchant
Center Market Insights, TikTok Shop Analytics and Google Trends are read from
CSV files in one normalized layout (see `python -m soven.market template`).
Nothing logs in to those services or scrapes them: copy the figures into the
template. The one native layout parsed is the Google Trends "interest over
time" download, saved as google_trends__<exact product name>.csv.

amazon_public holds what you read yourself on an Amazon product page, and
retailer holds price and stock you read on a store's page. Rows with an empty
value are unfilled worksheet rows and are skipped.

    data/market/imports/<source>*.csv
"""

import csv
import os
from datetime import timedelta
from pathlib import Path

from soven.market.models import METRICS, Observation, now_utc, parse_day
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
    "amazon_public": ("sales_rank", "rating", "review_count", "price", "purchase_indicator"),
    "retailer": ("price", "availability"),
}
TRENDS_MARKETS = {"united states": "US", "worldwide": "WORLD"}


def trends_rows(path: Path) -> list:
    """Template rows from a native Google Trends timeline download."""

    lines = list(csv.reader(path.read_text(encoding="utf-8-sig").splitlines()))
    start = next((i for i, row in enumerate(lines)
                  if row and row[0] in ("Day", "Week", "Month")), None)
    if start is None or len(lines[start]) != 2:
        raise ValueError("expected one search term over Day, Week or Month")
    unit, header = lines[start]
    term, _, place = header.rpartition(": (")
    market = TRENDS_MARKETS.get(place.rstrip(")").lower())
    if not market:
        raise ValueError(f"unknown Trends region in {header!r}")
    name = path.stem.partition("__")[2] or term
    rows = []
    for row in lines[start + 1:]:
        if len(row) != 2:
            continue
        first = parse_day(row[0] + "-01" if unit == "Month" else row[0])
        if unit == "Month":
            last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
        else:
            last = first + timedelta(days=6 if unit == "Week" else 0)
        if last >= now_utc().date():
            continue                      # an unfinished period reads as a fall
        rows.append({"product_name": name, "metric": "search_interest",
                     "value": "0.5" if row[1] == "<1" else row[1], "status": "verified",
                     "period_start": first.isoformat(), "period_end": last.isoformat(),
                     "market": market, "unit": "index", "source_ref": f"{path.name} ({term})"})
    return rows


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
            try:
                rows = self._rows(path)
            except (ValueError, UnicodeDecodeError) as error:
                result.errors.append(f"{path.name}: {error}")
                continue
            for number, row in enumerate(rows, 2):
                if "value" in row and not (row["value"] or "").strip():
                    continue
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

    def _rows(self, path: Path) -> list:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            if "product_name" in (reader.fieldnames or []):
                return list(reader)
        if self.name == "google_trends":
            return trends_rows(path)
        raise ValueError("not in the template layout (see `python -m soven.market template`)")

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
