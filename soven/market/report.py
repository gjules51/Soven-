"""Structured research reports (JSON) and their readable form (Markdown)."""

from soven.market import analysis, shortlist
from soven.market.models import DEMAND_METRICS, SALES_METRICS

NEXT_STEPS = {
    "sales_evidence": "Add sales figures from an authorized source (eBay Product Research, "
                      "Amazon Product Opportunity Explorer, TikTok Shop).",
    "demand_growth": "Add at least two periods of search interest (Google Trends export).",
    "marketplace_performance": "Record sales rank, sell-through or rating with review count.",
    "cross_source_confirmation": "Confirm with a second independent source.",
    "competition_saturation": "Record the competing listing or seller count.",
    "seasonality_consistency": "Collect four or more periods, ideally twelve months.",
}


def product_entry(product, observations, result) -> dict:
    rows = [o for o in observations
            if o.product_key == product.key and o.market == result.market]
    refs = [{"source": o.source, "ref": o.source_ref, "metric": o.metric, "value": o.value,
             "unit": o.unit, "status": o.status, "period": [o.period_start, o.period_end],
             "collected_at": o.collected_at, "freshness": o.freshness(), "market": o.market}
            for o in rows]
    return {
        "key": product.key,
        "name": product.name,
        "category": product.category or "uncategorized",
        "description": product.description,
        "status": result.status,
        "product_type": product.product_type,
        "opportunity_score": result.total,
        "score_range": [result.low, result.high],
        "data_completeness": result.completeness,
        "strong": result.strong,
        "why": result.why,
        "score_components": result.components,
        "evidence_confidence": {"score": result.confidence.score,
                                "level": result.confidence.level,
                                "parts": result.confidence.parts},
        "verified_sales": [r for r in refs if r["metric"] in SALES_METRICS
                           and r["status"] == "verified"],
        "estimated_sales": [r for r in refs if r["metric"] in SALES_METRICS
                            and r["status"] == "estimated"],
        "search_demand": [r for r in refs if r["metric"] in DEMAND_METRICS],
        "trends": analysis.trends(rows),
        "price_history": analysis.price_history(rows),
        "competition": analysis.competition(rows),
        "sources": refs,
        "discovered_in": product.mentions,
        "risks": result.risks,
        "missing": result.missing,
        "next_steps": [NEXT_STEPS[name] for name in result.missing],
    }


def _line(value) -> str:
    """Keep imported or web text from breaking the report's layout."""

    return " ".join(str(value).split()).replace("|", "/")


def _rows(items) -> list:
    return [f"  - {r['value']:g} {r['unit'] or r['metric']} ({r['source']}, "
            f"{r['period'][0]} to {r['period'][1]}, {r['status']}, {r['freshness']}): "
            f"{_line(r['ref'])}" for r in items]


def _types(groups) -> list:
    out = ["", "## Product types, ranked within each category"]
    for category in dict.fromkeys(g["category"] for g in groups):
        out += ["", f"### {_line(category)}", "",
                "| Type | Score (range) | Confidence | Data | Publications | Items |",
                "| --- | --- | --- | --- | --- | --- |"]
        for g in [g for g in groups if g["category"] == category]:
            out.append(f"| {_line(g['type'])} | {g['total']:g} ({g['low']:g} to {g['high']:g}) "
                       f"| {g['confidence']['score']} | {g['completeness']}% "
                       f"| {_line(', '.join(g['publishers']))} "
                       f"| {_line('; '.join(g['members']))} |")
    return out


def markdown(data: dict) -> str:
    out = [f"# Market Intelligence: {_line(data['title'])}", "",
           f"Market: {data['market']}. Generated: {data['generated_at']}.", ""]
    for source, note in data.get("source_notes", {}).items():
        out.append(f"- Source {source}: {_line(note)}")
    if data.get("alerts"):
        out += ["", "## Alerts", *(f"- {_line(a)}" for a in data["alerts"])]
    if data.get("errors"):
        out += ["", "## Problems", *(f"- {_line(e)}" for e in data["errors"])]
    spend = data.get("spending")
    if spend:
        out += ["", "## Claude usage", f"- ${spend['spent_usd']:.4f} of a ${spend['limit_usd']:.2f} "
                f"limit, {spend['calls']} calls: "
                + ", ".join(f"{k} ${v:.4f}" for k, v in spend["by_purpose"].items())]
        if spend["stopped"]:
            out.append(f"- Stopped: {_line(spend['stopped'])}")
    if data.get("shortlist", {}).get("entries"):
        out += ["", shortlist.markdown(data["shortlist"])]
    if data.get("product_types"):
        out += _types(data["product_types"])
    if data.get("consulted"):
        out += ["", "## Pages consulted",
                *(f"- [{_line(c['category'])}] {_line(c['outcome'])}: {_line(c['url'])}"
                  for c in data["consulted"])]
    if not data["products"]:
        out += ["", "No products with evidence or mentions were found."]
    for item in data["products"]:
        conf = item["evidence_confidence"]
        label = item["status"].replace("_", " ")
        out += ["", f"## {_line(item['name'])}", "",
                f"**{label}.** Opportunity {item['opportunity_score']}/100, "
                f"confidence {conf['score']}/100 ({conf['level']}), "
                f"data completeness {item.get('data_completeness', 0)}%. "
                f"Category: {_line(item['category'])}.", ""]
        if item["description"]:
            out += [_line(item["description"]), ""]
        if item.get("why"):
            out.append(f"- Why: {_line(item['why'])}")
        out.append("- Score: " + ", ".join(
            f"{n.replace('_', ' ')} {c['points']}/{c['max']}" + ("" if c["has_data"] else " (no data)")
            for n, c in item["score_components"].items()))
        for title, key in (("Verified sales", "verified_sales"),
                           ("Estimated sales", "estimated_sales"),
                           ("Search demand (not sales)", "search_demand")):
            out.append(f"- {title}:" + ("" if item[key] else " none"))
            out += _rows(item[key])
        growth = [f"{t['metric']} {t['growth']:+.0%} ({t['source']})"
                  for t in item["trends"] if t["growth"] is not None]
        out.append("- Growth: " + (", ".join(growth) or "not enough history"))
        history = item["price_history"]
        out.append("- Price history: " + (", ".join(
            f"{p['period_end']} {p['price']:g} {p['currency']}" for p in history[-8:]) or "none"))
        comp = item["competition"]
        prices = ", ".join(f"{c} {p['low']:g} to {p['high']:g}" for c, p in comp["prices"].items())
        out.append(f"- Competition: {comp['listings_observed']} listings observed"
                   + (f" ({prices})" if prices else "")
                   + f"; saturation {comp['saturation']}")
        others = {r["ref"]: r["source"] for r in item["sources"]}
        cited = [*(f"{s}: {ref}" for ref, s in others.items()), *item["discovered_in"]]
        out.append("- Sources: " + ("; ".join(_line(c) for c in cited) or "none"))
        out.append("- Risks: " + (" ".join(item["risks"]) or "none noted"))
        out.append("- Next: " + (" ".join(item["next_steps"]) or "review before acting"))
    if data.get("possible_duplicates"):
        out += ["", "## Possible duplicates to check",
                *(f"- {_line(a)} / {_line(b)}" for a, b in data["possible_duplicates"])]
    return "\n".join(out) + "\n"
