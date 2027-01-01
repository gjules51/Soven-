"""Market Intelligence runs. Providers are mocked here and only here."""

import json

import pytest

from soven.market import monitor
from soven.market.department import MarketIntelligence
from soven.market.limits import SourceError
from soven.market.sources.base import Document, SourceAdapter, SourceResult
from soven.market.sources.exports import SOURCES, ExportAdapter
from soven.market.store import MarketStore
from soven.runtime import create_runtime
from tests.test_market_core import row, write

@pytest.fixture
def runtime(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return create_runtime(mock_only=True)


class FakeWeb(SourceAdapter):
    name, access, paid = "firecrawl", "api", True

    def __init__(self, error=None):
        self.calls, self.error = 0, error

    def status(self):
        return True, "test"

    def collect(self, query):
        self.calls += 1
        if self.error:
            raise self.error
        return SourceResult(documents=[Document("https://example.test/a", "t",
                                                "Shoppers love the Bamboo Drawer Divider.")])


def build(tmp_path, runtime, web=None):
    adapters = {name: ExportAdapter(name, tmp_path / "imports") for name in SOURCES}
    if web:
        adapters["firecrawl"] = web
    return MarketIntelligence(runtime, MarketStore(tmp_path / "store"), adapters)


def test_full_run_uses_handoffs_and_saves_a_report(tmp_path, runtime):
    write(tmp_path / "imports", "ebay_research", row(),
          row(metric="price", value="12.50", unit="USD", seller="s1", listing_id="L1"))
    write(tmp_path / "imports", "google_trends",
          row(metric="search_interest", value="30", period_start="2026-11-01",
              period_end="2026-11-30"),
          row(metric="search_interest", value="60"))
    department = build(tmp_path, runtime)
    data = department.research("drawer organizers")
    item, = data["products"]
    assert item["status"] == "verified_sales"
    assert item["competition"]["prices"]["USD"]["median"] == 12.5
    assert len(runtime.get_all_handoff_history()) == 4
    # built on licensed exports, so nothing of it lands in the results folder
    assert (tmp_path / "store" / "private" / f"report-{data['session']}.md").exists()
    assert not (tmp_path / "store" / f"report-{data['session']}.md").exists()
    assert not (tmp_path / "store" / "observations.jsonl").exists()
    assert monitor.tracked(department.store)[0]["name"] == "Bamboo Drawer Divider"
    assert monitor.weekly_report(department.store)["products"]


def test_paid_source_needs_approval(tmp_path, runtime):
    web = FakeWeb()
    data = build(tmp_path, runtime, web).research("organizers")
    assert web.calls == 0 and "needs approval" in data["source_notes"]["firecrawl"]
    assert data["products"] == []


def test_mock_model_and_failed_source_never_create_products(tmp_path, runtime):
    data = build(tmp_path, runtime, FakeWeb()).research("organizers", approve_paid=True)
    assert data["products"] == [] and "extraction unavailable" in " ".join(data["errors"])


def test_failed_source_is_reported(tmp_path, runtime):
    department = build(tmp_path, runtime, FakeWeb(SourceError("HTTP 401")))
    data = department.research("organizers", approve_paid=True)
    assert data["products"] == [] and "HTTP 401" in " ".join(data["errors"])
    assert department.store.sessions()[0]["status"] == "completed_with_errors"


def test_discovered_names_must_appear_in_the_page(tmp_path, runtime, monkeypatch):
    reply = json.dumps([{"name": "Bamboo Drawer Divider"}, {"name": "Invented Gadget"}])
    monkeypatch.setattr(runtime, "ask", lambda *a, **k: reply)
    data = build(tmp_path, runtime, FakeWeb()).research("organizers", approve_paid=True)
    item, = data["products"]
    assert item["name"] == "Bamboo Drawer Divider"
    assert item["status"] == "unverified_discovery_candidate"
    assert item["opportunity_score"] == 20
    assert item["data_completeness"] == 10 and item["evidence_confidence"]["level"] == "low"
