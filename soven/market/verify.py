"""Verification report for selected products, from stored observations only.

Each kind of evidence has its own section and every figure names its source,
period and record. Figures from different marketplaces are never added
together, and one marketplace is never presented as the whole market.
"""

from soven.market import analysis, imports, quarantine, scoring
from soven.market.models import SALES_METRICS, now_utc

COVERS = {"ebay_research": "eBay", "amazon_poe": "Amazon", "amazon_public": "Amazon",
          "tiktok_shop": "TikTok Shop", "merchant_center": "Google Shopping",
          "retailer": "the named retailer", "google_trends": "Google searches",
          "public_research": "the cited publication"}
SECTIONS = (("actual_sold_units", "Actual sold units"),
            ("estimated_sales", "Estimated sales"),
            ("search_interest", "Search interest (not sales)"),
            ("marketplace_rankings", "Marketplace rankings and indicators"),
            ("price_history", "Price history and availability"),
            ("competition", "Competition"))


def section_of(o) -> str:
    if o.metric in SALES_METRICS and o.status != "inferred":
        # revenue is not units, so even a verified one is kept out of sold units
        if o.metric == "units_sold" and o.status == "verified":
            return "actual_sold_units"
        return "estimated_sales"
    return {"search_volume": "search_interest", "search_interest": "search_interest",
            "price": "price_history", "availability": "price_history",
            "competitor_listing_count": "competition", "seller_count": "competition",
            "sales_rank": "marketplace_rankings", "sell_through_rate": "marketplace_rankings",
            "rating": "marketplace_rankings", "review_count": "marketplace_rankings",
            "purchase_indicator": "marketplace_rankings"}.get(o.metric, "")


def product_report(product, observations, market="US", withheld_pages=()) -> dict:
    rows = sorted((o for o in observations
                   if o.product_key == product.key and o.market == market.upper()
                   and o.source_ref not in withheld_pages),
                  key=lambda o: (o.period_end, o.source, o.metric))
    sections = {key: [] for key, _ in SECTIONS}
    for o in rows:
        if section_of(o):
            sections[section_of(o)].append({
                "metric": o.metric, "value": o.value, "unit": o.unit, "status": o.status,
                "source": o.source, "covers": COVERS.get(o.source, o.source),
                "period": [o.period_start, o.period_end], "collected_at": o.collected_at,
                "freshness": o.freshness(), "seller": o.seller, "source_ref": o.source_ref})
    sold = sorted({r["covers"] for r in sections["actual_sold_units"]})
    missing = [title for key, title in SECTIONS if not sections[key]]
    if sold:
        coverage = (f"Actual sales are known for {', '.join(sold)} only. "
                    "Sales across the whole market are unknown.")
    else:
        coverage = "No actual sold units for any marketplace."
    result = scoring.score(product.key, rows, market,
                           publishers=[u for u in product.mentions if u not in withheld_pages])
    return {"key": product.key, "name": product.name, "category": product.category,
            "coverage": coverage, "sections": sections, "missing": missing,
            "trends": analysis.trends(rows), "competition_summary": analysis.competition(rows),
            "opportunity_score": result.total,
            "evidence_confidence": result.confidence.score,
            "data_completeness": result.completeness, "risks": result.risks,
            "discovered_in": [u for u in product.mentions if u not in withheld_pages]}


def build(store, names, market="US") -> dict:
    catalog, history = store.load_catalog(), store.observations()
    pages, withheld = quarantine.load(store.folder)
    products, problems = [], []
    for name in names:
        product = imports.find(catalog, name)
        if product is None:
            problems.append(f"'{name}' does not match one catalogued product")
        elif product.key in withheld:
            problems.append(f"'{name}' is quarantined")
        else:
            products.append(product_report(product, history, market, pages))
    return {"title": "Product verification", "market": market.upper(),
            "generated_at": now_utc().isoformat(timespec="seconds"),
            "products": products, "problems": problems}


def markdown(data: dict) -> str:
    clean = lambda v: " ".join(str(v).split()).replace("|", "/")
    out = [f"# {data['title']}", "", f"Market: {data['market']}. {data['generated_at']}.",
           *(f"- Problem: {clean(p)}" for p in data["problems"])]
    for item in data["products"]:
        out += ["", f"## {clean(item['name'])}", "", item["coverage"], "",
                f"Opportunity {item['opportunity_score']:g}, confidence "
                f"{item['evidence_confidence']}, data completeness {item['data_completeness']}%."]
        for key, title in SECTIONS:
            out += ["", f"### {title}", ""]
            out += [f"- {r['metric'].replace('_', ' ')}: {r['value']:g} {clean(r['unit'])} "
                    f"({r['covers']} only; {r['source']}, {r['period'][0]} to {r['period'][1]}, "
                    f"{r['status']}, {r['freshness']}) {clean(r['source_ref'])}"
                    for r in item["sections"][key]] or ["Missing."]
        out += ["", "### Missing evidence", "",
                ", ".join(item["missing"]) or "Every section has at least one figure.",
                "", "Discovered in: " + ("; ".join(item["discovered_in"]) or "no active source"),
                "Risks: " + (" ".join(item["risks"]) or "none noted")]
    return "\n".join(out) + "\n"
