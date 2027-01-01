"""Trends, price history and competition, from stored observations only."""

from statistics import median

from soven.market.models import (COMPETITION_METRICS, DEMAND_METRICS, SALES_METRICS,
                                 CompetitorListing)


def series(observations: list, metrics: tuple) -> dict:
    """{(source, metric, unit, period length, export): [(period_end, value, status)]},
    oldest first. Inferred values are left out, and different period lengths
    are never compared with each other."""

    out = {}
    for o in observations:
        if o.metric in metrics and o.status != "inferred" and not o.listing_id:
            length = "month" if 28 <= o.period_days <= 31 else o.period_days
            # a search interest index is only comparable inside one export
            export = o.source_ref if o.metric == "search_interest" else ""
            out.setdefault((o.source, o.metric, o.unit, length, export), []).append(
                (o.period_end, o.value, o.status))
    return {key: sorted(points) for key, points in out.items()}


def growth(points: list) -> float | None:
    """Change from the first to the latest period, as a fraction."""

    if len(points) < 2 or points[0][1] <= 0:
        return None
    return (points[-1][1] - points[0][1]) / points[0][1]


def trends(observations: list) -> list:
    out = []
    for (source, metric, unit, length, _), points in series(
            observations, DEMAND_METRICS + SALES_METRICS).items():
        change = growth(points)
        out.append({"source": source, "metric": metric, "periods": len(points),
                    "from": points[0][0], "to": points[-1][0], "latest": points[-1][1],
                    "growth": None if change is None else round(change, 3)})
    return out


def price_history(observations: list) -> list:
    rows = [{"period_end": o.period_end, "price": o.value, "currency": o.unit,
             "source": o.source, "seller": o.seller, "status": o.status,
             "source_ref": o.source_ref}
            for o in observations if o.metric == "price"]
    return sorted(rows, key=lambda r: (r["period_end"], r["source"]))


def competitor_listings(observations: list) -> list:
    return [CompetitorListing(o.product_key, o.source, o.listing_id, o.seller, o.value,
                              o.unit, o.period_end, o.source_ref)
            for o in observations
            if o.metric == "price" and (o.listing_id or o.seller) and o.status != "inferred"]


def competition(observations: list) -> dict:
    listings = competitor_listings(observations)
    latest = {}
    for item in sorted(listings, key=lambda x: x.observed):
        latest[(item.source, item.listing_id, item.seller, item.currency)] = item
    prices = {}
    for item in latest.values():
        prices.setdefault(item.currency, []).append(item.price)
    counts = sorted((o for o in observations
                     if o.metric in COMPETITION_METRICS and o.status != "inferred"),
                    key=lambda o: o.period_end)
    count = counts[-1] if counts else None
    saturation = "unknown"
    if count:
        saturation = "low" if count.value < 50 else "medium" if count.value < 1000 else "high"
    return {"listings_observed": len(latest),
            "prices": {c: {"low": min(v), "median": median(v), "high": max(v)}
                       for c, v in prices.items()},
            "reported_count": None if not count else
            {"metric": count.metric, "value": count.value, "source": count.source,
             "as_of": count.period_end},
            "saturation": saturation}
