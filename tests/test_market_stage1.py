"""Stage 1: page discovery, type grouping, scoring and the spending limit."""

import json
import urllib.error
from types import SimpleNamespace as NS

import pytest

from soven.market import scoring
from soven.market.claude import MeteredClaude, READ_MODEL
from soven.market.department import MarketIntelligence
from soven.market.limits import BudgetExceeded, SourceError
from soven.market.quality import site
from soven.market.sources.web_pages import WebPagesAdapter, read_page
from soven.market.store import MarketStore
from soven.runtime import create_runtime


def usage(inp=1000, out=100, searches=0):
    return NS(input_tokens=inp, output_tokens=out, cache_read_input_tokens=0,
              cache_creation_input_tokens=0,
              server_tool_use=NS(web_search_requests=searches))


class FakeClient:
    """Stands in for the Anthropic client."""

    def __init__(self, out=100, error=None, reply="[]"):
        self.created, self.out, self.error, self.reply = 0, out, error, reply
        self.messages = self

    def count_tokens(self, **_):
        return NS(input_tokens=1000)

    def create(self, **request):
        self.created += 1
        if self.error:
            raise self.error
        if request.get("tools"):
            hits = [NS(url="https://a.example.com/x", title="A"),
                    NS(url="https://b.example.org/y", title="B")]
            content = [NS(type="web_search_tool_result", content=hits)]
        else:
            content = [NS(type="text", text=self.reply)]
        return NS(content=content, usage=usage(out=self.out), model=request["model"])


@pytest.fixture(autouse=True)
def no_usage_log(monkeypatch):
    monkeypatch.setattr("soven.usage.record_claude", lambda *a, **k: None)
    monkeypatch.delenv("SOVEN_WEB_OFF", raising=False)


def test_a_call_that_could_pass_the_limit_is_never_made():
    client = FakeClient()
    claude = MeteredClaude(client, limit_usd=0.10)
    claude.complete("p")                       # reserve $0.062
    assert claude.spent == pytest.approx(0.003)
    claude.limit = 0.05
    with pytest.raises(BudgetExceeded):
        claude.complete("p")
    with pytest.raises(BudgetExceeded):        # once stopped, stays stopped
        claude.search("q")
    assert client.created == 1 and claude.spent <= 0.10


def test_unknown_billing_is_charged_and_rejections_are_not():
    claude = MeteredClaude(FakeClient(error=TimeoutError("slow")), limit_usd=2)
    with pytest.raises(SourceError):
        claude.search("q")
    assert claude.spent == pytest.approx(0.20)
    rejected = RuntimeError("bad request")
    rejected.status_code = 400
    claude = MeteredClaude(FakeClient(error=rejected), limit_usd=2)
    with pytest.raises(SourceError):
        claude.search("q")
    assert claude.spent == 0


def test_exceeding_a_reserve_stops_further_calls():
    claude = MeteredClaude(FakeClient(out=50_000), limit_usd=2)
    claude.complete("p")
    with pytest.raises(BudgetExceeded):
        claude.complete("p")


def test_pages_are_read_only_where_allowed():
    def open_url(url):
        if url.endswith("robots.txt"):
            if "closed" in url:
                return "text/plain", "User-agent: *\nDisallow: /"
            raise urllib.error.HTTPError(url, 404, "none", {}, None)
        return "text/html", "<p>" + "Useful words. " * 100 + "</p>"

    assert read_page("https://blog.example.com/a", open_url)[1] == ""
    assert "robots" in read_page("https://closed.example.com/a", open_url)[1]
    assert "policy" in read_page("https://www.amazon.com/dp/1", open_url)[1]
    assert "public" in read_page("http://127.0.0.1/", open_url)[1]
    assert site("https://www.news.example.co.uk/x") == "example.co.uk"


def test_run_cites_each_page_groups_by_type_and_caps_unverified(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    reply = json.dumps([{"name": "Acme Drawer Tray", "type": "drawer organizer"},
                        {"name": "Bolt Drawer Box", "type": "Drawer Organizer"},
                        {"name": "Acme 6-pack", "type": "storage"},
                        {"name": "Invented Thing", "type": "thing"}])
    claude = MeteredClaude(FakeClient(reply=reply), limit_usd=2)
    text = "Try the Acme Drawer Tray, the Bolt Drawer Box and the Acme 6-pack."
    web = WebPagesAdapter(claude, reader=lambda url: (text, ""))
    department = MarketIntelligence(create_runtime(mock_only=True),
                                    MarketStore(tmp_path / "store"),
                                    {"web_pages": web}, claude=claude)
    data = department.research("products", approve_paid=True, categories=["home"])

    assert {p["name"] for p in data["products"]} == {"Acme Drawer Tray", "Bolt Drawer Box"}
    group, = data["product_types"]
    assert group["type"] == "drawer organizer" and len(group["members"]) == 2
    assert group["publishers"] == ["example.com", "example.org"]
    assert group["total"] == 40 and group["high"] == 50 and not group["strong"]
    assert len(group["pages"]) == 2 and len(data["consulted"]) == 2
    assert data["spending"]["spent_usd"] <= 2 and "sales" in group["why"]


def test_two_tools_repeating_one_origin_count_once():
    from tests.test_market_core import obs
    rows = [obs(source="amazon_poe", metric="search_volume", status="estimated", origin="amazon"),
            obs(source="public_research", metric="review_count", status="estimated",
                origin="amazon")]
    assert scoring.confirming_sources(rows) == {"amazon"}
