"""
Phase 2 from end to end on made-up data: suppliers -> research -> profit ->
listings -> storefront. Safe to repeat: unchanged things aren't stored twice.
"""

from soven.commerce import simulated
from soven.commerce.errors import CommerceError
from soven.commerce.research import BORDERLINE, PROMISING

RESEARCHER, WRITER = "agent:commerce.research", "agent:commerce.store_builder"


def run(manager) -> dict:
    if manager.config.mode != "mock":
        raise CommerceError("The simulation only runs in mock mode.")
    store, research = manager.store, manager.research
    known = {p["sku"]: p["id"] for p in store.products()}
    ids = []
    for item in simulated.PRODUCTS:
        product = known.get(item["sku"]) or store.add_product(
            item["sku"], item["name"], RESEARCHER, category=item["category"],
            facts=item["facts"], facts_quality="mock")["id"]
        for name, value in item["signals"].items():
            research.note_signal(name, value, "mock", simulated.SOURCE, product_id=product)
        ids.append(product)

    synced = manager.suppliers.sync(RESEARCHER)
    results = {i: research.evaluate(i, RESEARCHER) for i in ids}
    # Only products worth selling get a page.
    chosen = [i for i, r in results.items() if r["verdict"] in (PROMISING, BORDERLINE)]
    for product in chosen:
        manager.builder.draft_listing(product, WRITER)
    if chosen:
        manager.builder.draft_storefront(WRITER)
    return {"suppliers": synced, "results": research.ranking(), "drafts": manager.builder.drafts()}
