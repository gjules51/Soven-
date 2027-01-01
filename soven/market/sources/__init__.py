"""Source adapters. Each is independent: add, remove or replace one here."""

from soven.market.sources.exports import SOURCES, ExportAdapter
from soven.market.sources.firecrawl import FirecrawlAdapter
from soven.market.sources.web_research import WebResearchAdapter


def default_adapters(budget=None, imports=None) -> dict:
    adapters = [FirecrawlAdapter(budget=budget), WebResearchAdapter(budget=budget),
                *(ExportAdapter(name, imports) for name in SOURCES)]
    return {a.name: a for a in adapters}
