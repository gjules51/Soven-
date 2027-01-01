"""Quarantine, imports and the verification report. No network, no model calls."""

import json

import pytest

from soven.market import imports, monitor, scoring, shortlist, verify
from soven.market.identity import Catalog
from soven.market.models import Observation
from soven.market.sources.exports import COLUMNS
from soven.market.store import MarketStore

NAME = "Acme X200 Jump Starter"
PAGE, BAD = "https://www.target.com/p/x", "https://www.amzn.com/Best-Sellers"


def make(tmp_path, pages=(PAGE,)):
    store = MarketStore(tmp_path)
    catalog = Catalog()
    product = catalog.resolve(NAME, "automotive")
    product.product_type, product.mentions = "jump starter", list(pages)
    store.save_catalog(catalog)
    return store, product


def write(folder, name, *rows):
    folder.mkdir(exist_ok=True)
    lines = [",".join(COLUMNS)]
    for row in rows:
        full = {"product_name": NAME, "market": "US", "status": "verified",
                "period_start": "2026-11-01", "period_end": "2026-11-30",
                "source_ref": "record-1", **row}
        lines.append(",".join(str(full.get(c, "")) for c in COLUMNS))
    (folder / name).write_text("\n".join(lines) + "\n", encoding="utf-8")


def quarantine(tmp_path, product, pages=(BAD,), whole=True):
    (tmp_path / "quarantine.json").write_text(json.dumps({"entries": [{
        "reason": "t", "pages": list(pages),
        "products": {product.key: product.name} if whole else {}}]}))


def test_imports_build_a_sectioned_report_and_stay_private(tmp_path):
    store, product = make(tmp_path)
    folder = tmp_path / "in"
    write(folder, "ebay_research.csv", {"metric": "units_sold", "value": 40},
          {"metric": "price", "value": 59.5, "unit": "USD"}, {"metric": "units_sold", "value": ""})
    write(folder, "amazon_public.csv", {"metric": "purchase_indicator", "value": 1000},
          {"metric": "sales_rank", "value": 12})
    write(folder, "retailer.csv", {"metric": "availability", "value": 1, "seller": "Target"})
    write(folder, "public_research.csv",
          {"metric": "units_sold", "value": 900, "status": "estimated"})
    assert imports.run(store, folder) == {
        "rows": {"amazon_public": 2, "ebay_research": 2, "public_research": 1, "retailer": 1},
        "saved": 6, "errors": []}
    assert not (tmp_path / "observations.jsonl").exists()          # licensed: private only
    item = verify.build(store, [NAME])["products"][0]
    sections = item["sections"]
    assert [r["value"] for r in sections["actual_sold_units"]] == [40]
    assert [r["value"] for r in sections["estimated_sales"]] == [900]
    assert {r["metric"] for r in sections["marketplace_rankings"]} == {
        "purchase_indicator", "sales_rank"}
    assert all(r["source_ref"] == "record-1" for rows in sections.values() for r in rows)
    assert "eBay only" in item["coverage"] and "whole market are unknown" in item["coverage"]
    assert "Search interest (not sales)" in item["missing"]
    assert "Missing." in verify.markdown(verify.build(store, [NAME]))


def test_a_purchase_badge_is_not_sales_and_one_source_cannot_be_strong():
    def obs(source, metric, value):
        return Observation("p1", source, metric, value, "verified", "US", "2026-11-01",
                           "2026-11-30", "2026-12-01T00:00:00+00:00", "r")
    badge = scoring.score("p1", [obs("amazon_public", "purchase_indicator", 10_000)])
    assert not badge.components["sales_evidence"]["has_data"]
    one = scoring.score("p1", [obs("ebay_research", "units_sold", 10_000),
                               obs("ebay_research", "sales_rank", 1),
                               obs("amazon_public", "rating", 5),
                               obs("amazon_public", "review_count", 9000)])
    assert one.components["sales_evidence"]["points"] == 20 and not one.strong
    assert any("not the market" in r for r in one.risks)


def test_native_google_trends_download(tmp_path):
    store, _ = make(tmp_path)
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / f"google_trends__{NAME}.csv").write_text(
        "Category: All categories\n\nWeek,acme x200: (United States)\n"
        "2026-11-01,<1\n2026-11-08,40\n2099-01-01,9\n", encoding="utf-8")
    assert imports.run(store, folder)["saved"] == 2          # the unfinished week is left out
    rows = verify.build(store, [NAME])["products"][0]["sections"]["search_interest"]
    assert [r["value"] for r in rows] == [0.5, 40]


def test_unknown_and_quarantined_products_are_refused(tmp_path):
    store, product = make(tmp_path)
    folder = tmp_path / "in"
    write(folder, "retailer.csv", {"metric": "price", "value": 1, "unit": "USD",
                                   "product_name": "Somebody Else Z9"})
    result = imports.run(store, folder)
    assert result["saved"] == 0 and "does not match" in result["errors"][0]
    assert len(store.load_catalog().products) == 1
    quarantine(tmp_path, product)
    assert "quarantined" in verify.build(store, [NAME])["problems"][0]


def test_quarantine_hides_from_active_outputs_and_keeps_the_records(tmp_path):
    store, product = make(tmp_path, [BAD, PAGE])
    store.save_scores([{"product_key": product.key, "market": "US", "total": 20,
                        "name": NAME, "at": "2026-12-01"}])
    quarantine(tmp_path, product)
    assert monitor.tracked(store) == []
    assert monitor.weekly_report(store)["products"] == []
    data = shortlist.build(store.load_catalog(), [], withheld=({BAD}, {product.key}))
    assert data["entries"] == []
    assert product.key in store.load_catalog().products and store.scores()[0]["total"] == 20


def test_a_quarantined_page_alone_is_ignored(tmp_path):
    store, product = make(tmp_path, [BAD, PAGE])
    data = shortlist.build(store.load_catalog(), [], withheld=({BAD}, set()))
    assert [s["url"] for s in data["entries"][0]["sources"]] == [PAGE]
    assert store.load_catalog().products[product.key].mentions == [BAD, PAGE]


def test_comparison_uses_ebay_figures_and_leaves_gaps_blank(tmp_path):
    store, _ = make(tmp_path)
    folder = tmp_path / "in"
    write(folder, "ebay_research.csv",
          {"metric": "units_sold", "value": 90, "period_start": "2026-10-03",
           "period_end": "2026-12-31"},
          {"metric": "avg_sold_price", "value": 21.5, "unit": "USD"},
          {"metric": "sell_through_rate", "value": 130})
    write(folder, "retailer.csv", {"metric": "price", "value": 99, "unit": "USD"})
    assert imports.run(store, folder)["errors"] == []
    data = verify.build(store, [NAME])
    row = data["comparison"][0]
    assert (row["days"], row["per_30_days"], row["avg_sold_price"]) == (90, 30, 21.5)
    assert row["active_listings"] is None
    assert "not supplied" in verify.markdown(data)
