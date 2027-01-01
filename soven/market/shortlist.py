"""A short, reviewable list of identifiable products from stored records."""

from dataclasses import replace

from soven.market import quality, scoring
from soven.market.identity import normalize_name

PER_CATEGORY, PER_TYPE, TOTAL = 10, 2, 30


def _page_names(products) -> dict:
    out = {}
    for p in products:
        for url in p.mentions:
            out.setdefault(url, set()).add(normalize_name(p.name))
    return out


def build(catalog, observations, market="US", total=TOTAL, exclude=(), brands=(),
          withheld=(set(), set()), only_pages=None) -> dict:
    """Hand review against the source page: `exclude` maps a name to why it was
    removed, `brands` maps a name to the brand that page gives."""

    pages_out, keys_out = withheld

    def active(p):
        urls = [u for u in p.mentions if u not in pages_out
                and (only_pages is None or u in only_pages)]
        return replace(p, mentions=urls)

    # copies: the catalogue keeps every mention
    products = [active(p) for p in catalog.products.values() if p.key not in keys_out]
    products = [p for p in products if any(u.startswith("http") for u in p.mentions)]
    observations = [o for o in observations
                    if o.product_key not in keys_out and o.source_ref not in pages_out]
    pages = _page_names(products)
    exclude = {normalize_name(k): v for k, v in dict(exclude).items()}
    brands = {normalize_name(k): v for k, v in dict(brands).items()}
    accepted, rejected = [], []
    for p in products:
        sites = quality.independent_publishers(p.mentions, pages)
        reviewed = brands.get(normalize_name(p.name), "")
        problem = (exclude.get(normalize_name(p.name))
                   or ("" if reviewed else quality.name_problem(p.name, p.product_type, p.brand))
                   or quality.category_problem(p.name, p.product_type, p.category,
                                               p.own_category)
                   or ("" if sites else "only seller marketing or encyclopedia pages"))
        if problem:
            rejected.append((p.name, p.category, problem))
            continue
        result = scoring.score(p.key, observations, market, publishers=sites)
        accepted.append((p, result, sites))

    def rank(item):
        p, result, sites = item
        best = min(quality.SOURCE_ORDER.index(quality.source_class(u))
                   for u in p.mentions if u.startswith("http")
                   and quality.source_class(u) in quality.SOURCE_ORDER)
        return (-result.total, -result.confidence.score, best, len(p.name), p.name)

    unique = []
    for p, result, sites in sorted(accepted, key=rank):
        twin = next((u for u in unique if u[0].category == p.category and quality.same_product(
            u[0].name, p.name, u[0].product_type, p.product_type)), None)
        if twin:
            rejected.append((p.name, p.category, f"near-duplicate of {twin[0].name}"))
        else:
            unique.append((p, result, sites))

    # categories take turns, so one long list cannot crowd out the rest
    queues, chosen, types = {}, [], {}
    for item in unique:
        queues.setdefault(item[0].category, []).append(item)
    taken = dict.fromkeys(queues, 0)
    while len(chosen) < total and any(queues.values()):
        for category, queue in queues.items():
            while queue and len(chosen) < total and taken[category] < PER_CATEGORY:
                item = queue.pop(0)
                kind = (category, normalize_name(item[0].product_type))
                if types.get(kind, 0) < PER_TYPE:
                    types[kind] = types.get(kind, 0) + 1
                    taken[category] += 1
                    chosen.append(item)
                    break
            if taken[category] >= PER_CATEGORY:
                queue.clear()

    entries = []
    for p, result, sites in sorted(chosen, key=lambda i: (i[0].category, -i[1].total, i[0].name)):
        urls = sorted(u for u in p.mentions if u.startswith("http"))
        counted = [u for u in urls
                   if quality.source_class(u) not in quality.NOT_EVIDENCE]
        entries.append({
            "name": p.name, "type": p.product_type, "category": p.category,
            "brand": brands.get(normalize_name(p.name), p.brand),
            "sources": [{"url": u, "class": quality.source_class(u)} for u in counted],
            "why_included": f"Names a brand or model, passes the {p.category} check, and "
                            f"appears on {len(sites)} independent non-seller publication(s).",
            "opportunity_score": result.total, "score_range": [result.low, result.high],
            "evidence_confidence": result.confidence.score,
            "data_completeness": result.completeness,
            "missing": result.missing,
            "sales_data": "none" if result.status != "verified_sales" else "verified",
        })
    return {"entries": entries, "rejected": sorted(rejected),
            "considered": len(products), "passed": len(unique)}


def markdown(data: dict) -> str:
    out = [f"# Shortlist: {len(data['entries'])} identifiable products", "",
           "Candidates to research, not proven sellers.", ""]
    for e in data["entries"]:
        out += [f"## {e['name']}", "",
                f"- Type and category: {e['type']}, {e['category']}",
                *([f"- Brand (checked on the source page): {e['brand']}"] if e["brand"] else []),
                f"- Score {e['opportunity_score']:g} (range {e['score_range'][0]:g} to "
                f"{e['score_range'][1]:g}), confidence {e['evidence_confidence']}, "
                f"data completeness {e['data_completeness']}%",
                f"- Why: {e['why_included']}",
                f"- Sales data: {e['sales_data']}. Missing: "
                + ", ".join(m.replace("_", " ") for m in e["missing"]),
                "- Sources: " + "; ".join(f"{s['url']} ({s['class']})" for s in e["sources"]), ""]
    return "\n".join(out)
