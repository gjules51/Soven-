"""Market Intelligence: models, identity, scoring, storage and sources."""

from datetime import date

import pytest

from soven.market import scoring
from soven.market.identity import Catalog, valid_gtin
from soven.market.limits import (Budget, BudgetExceeded, Limits, TransientSourceError,
                                 with_retries)
from soven.market.models import Observation
from soven.market.sources.base import Query
from soven.market.sources.exports import COLUMNS, ExportAdapter
from soven.market.sources.firecrawl import FirecrawlAdapter
from soven.market.store import MarketStore

TODAY = date(2026, 12, 31)


def obs(metric="units_sold", value=100, source="ebay_research", status="verified",
        start="2026-12-01", end="2026-12-30", **extra):
    if metric in ("price", "sales_revenue"):
        extra.setdefault("unit", "USD")
    return Observation("p1", source, metric, value, status, "US", start, end,
                       "2026-12-31T00:00:00+00:00", "record-1", **extra)


def row(**changes):
    base = dict.fromkeys(COLUMNS, "")
    base.update(product_name="Bamboo Drawer Divider", metric="units_sold", value="120",
                status="verified", period_start="2026-12-01", period_end="2026-12-30",
                market="US", source_ref="export-row-1")
    base.update(changes)
    return ",".join(base[c] for c in COLUMNS)


def write(folder, name, *rows):
    folder.mkdir(exist_ok=True)
    (folder / f"{name}.csv").write_text("\n".join([",".join(COLUMNS), *rows]) + "\n")


@pytest.mark.parametrize("changes", [
    {"value": -1}, {"value": float("nan")}, {"value": True}, {"status": "guessed"},
    {"source_ref": ""}, {"end": "2026-11-01"}])
def test_invalid_observations_are_rejected(changes):
    values = {"product_key": "p", "source": "s", "metric": "units_sold", "value": 1,
              "status": "verified", "market": "US", "period_start": "2026-12-01",
              "period_end": "2026-12-30", "collected_at": "2026-12-31T00:00:00",
              "source_ref": "r"}
    changes = dict(changes)
    if "end" in changes:
        changes["period_end"] = changes.pop("end")
    with pytest.raises(ValueError):
        Observation(**{**values, **changes})


def test_identity_merges_same_product_and_keeps_different_ones_apart():
    catalog = Catalog()
    assert valid_gtin("036000291452") and not valid_gtin("036000291453")
    first = catalog.resolve("Bamboo Drawer Dividers", "home", {"upc": "036000291452"})
    assert catalog.resolve("Organizer XL", identifiers={"gtin": "0036000291452"}) is first
    assert catalog.resolve("the bamboo drawer divider") is first
    assert catalog.resolve("Bamboo Drawer Divider", identifiers={"upc": "012345678905"}) is not first
    assert catalog.resolve("Mouse", "pets") is not catalog.resolve("Mouse", "electronics")


def test_search_volume_is_never_sales():
    result = scoring.score("p1", [obs("search_volume", 10 ** 7, "amazon_poe")], today=TODAY)
    assert result.components["sales_evidence"] == {"points": 0, "max": 30, "has_data": False}
    assert result.status == "unverified_discovery_candidate"


def test_estimates_count_half_and_inferred_counts_nothing():
    points = {status: scoring.score("p1", [obs(value=10_000, status=status)],
                                    today=TODAY).components["sales_evidence"]["points"]
              for status in ("verified", "estimated", "inferred")}
    assert points == {"verified": 20, "estimated": 15, "inferred": 0}   # one source: capped at 20


def test_full_score_and_separate_confidence():
    rows = [obs(value=10_000), obs("sales_rank", 1, "amazon_poe"),
            obs("competitor_listing_count", 0, "amazon_poe")]
    for month, value in ((9, 40), (10, 40), (11, 40), (12, 80)):
        rows.append(obs("search_interest", value, "google_trends",
                        start=f"2026-{month:02}-01", end=f"2026-{month:02}-30"))
    result = scoring.score("p1", rows, today=TODAY)
    assert sum(c["max"] for c in result.components.values()) == 100
    assert result.components["demand_growth"]["points"] == 20
    assert result.components["cross_source_confirmation"]["points"] == 12
    assert result.status == "verified_sales" and 0 < result.confidence.score <= 100
    assert "Less than 12 months" in " ".join(result.risks)


def test_store_does_not_duplicate_and_keeps_revisions(tmp_path):
    store = MarketStore(tmp_path)
    assert store.add_observations([obs()]) == 1
    assert store.add_observations([obs()]) == 0
    assert store.add_observations([obs(value=130)]) == 1
    assert [o.value for o in store.observations()] == [130]


def test_exports_report_bad_rows_instead_of_filling_them(tmp_path):
    write(tmp_path, "google_trends", row(metric="units_sold"),
          row(metric="search_interest", value="<1"), row(metric="search_interest", value="55"))
    result = ExportAdapter("google_trends", tmp_path).collect(Query("x"))
    assert [r.fields["value"] for r in result.records] == [55]
    assert len(result.errors) == 2


def test_retries_and_limits(tmp_path):
    attempts = []

    def flaky():
        attempts.append(1)
        if len(attempts) < 3:
            raise TransientSourceError("429")
        return "ok"

    assert with_retries(flaky, sleep=lambda s: None) == "ok"
    budget = Budget(tmp_path / "spend.jsonl", Limits(10, 10, 0.02))
    budget.spend("x", 0.02)
    with pytest.raises(BudgetExceeded):
        budget.spend("x", 0.01)


def test_firecrawl_uses_basic_proxy_and_skips_restricted_pages():
    bodies = []

    def post(url, body, key):
        bodies.append(body)
        if url.endswith("search"):
            return {"data": {"web": [{"url": "https://a.test"}, {"url": "https://b.test"}]}}
        text = "Please complete the CAPTCHA" if "b.test" in body["url"] else "A product page"
        return {"data": {"markdown": text, "metadata": {"statusCode": 200}}}

    result = FirecrawlAdapter("k", post).collect(Query("x"))
    assert [d.url for d in result.documents] == ["https://a.test"]
    assert "restricted" in result.errors[0]
    assert {b["proxy"] for b in bodies if "url" in b} == {"basic"}


def test_trend_exports_are_not_compared_with_each_other():
    rows = [obs("search_interest", 10, "google_trends", start="2026-10-01", end="2026-10-30"),
            obs("search_interest", 90, "google_trends")]
    rows[1].source_ref = "another-export"
    assert not scoring.score("p1", rows, today=TODAY).components["demand_growth"]["has_data"]
