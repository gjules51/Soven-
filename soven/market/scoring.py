"""Opportunity score, evidence confidence and data completeness, kept apart.

Opportunity is the points earned out of the points that could be measured.
Missing data is never filled in: it is listed, and `low`/`high` show the
range if it turned out worst or best. Unverified products are capped at 50.
Inferred values never score. Search demand is never sales.

    sales evidence            30  units (else USD revenue) per 30 days, log scale
                                  to 10,000 units or $250,000; estimates count half;
                                  at most 20 when only one source has sales
    demand growth             20  median growth across series; +100% or more is full
    marketplace performance   15  average of sales rank, sell-through, reviews
    cross-source confirmation 15  independent origins with data: 2 = 8, 3 = 12,
                                  4+ = 15. With no data, separate publications that
                                  name the product: 1 = 3, 2 = 6, 3+ = 10
    competition/saturation    10  fewer listings or sellers scores higher
    seasonality/consistency   10  steadiness over 4+ periods

Confidence (independence 45, verified share 35, freshness 20) says how far to
trust the score. Completeness says how much of it was measured at all.
"""

import math
from statistics import mean, median, pstdev

from soven.market import analysis
from soven.market.models import (DEMAND_METRICS, MARKETPLACE_METRICS, SALES_METRICS,
                                 EvidenceConfidence, OpportunityScore)

WEIGHTS = {"sales_evidence": 30, "demand_growth": 20, "marketplace_performance": 15,
           "cross_source_confirmation": 15, "competition_saturation": 10,
           "seasonality_consistency": 10}
UNVERIFIED_CAP = 50.0
ONE_MARKET_SHARE = 2 / 3     # at most 20 of the 30 sales points from one marketplace
MENTION_POINTS = {0: 0, 1: 3, 2: 6}      # 3 or more publications: 10


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, value))


def _sales(observations):
    """The best single-source figure. Sources are never added together,
    because they can count the same sales."""

    for status, factor in (("verified", 1.0), ("estimated", 0.5)):
        for metric, unit, full in (("units_sold", None, 10_000), ("sales_revenue", "USD", 250_000)):
            rows = [o for o in observations if o.metric == metric and o.status == status
                    and (unit is None or o.unit == unit) and not o.listing_id]
            if not rows:
                continue
            latest = {}
            for o in sorted(rows, key=lambda x: x.period_end):
                latest[o.source] = o
            best = max(o.value * 30 / o.period_days for o in latest.values())
            return factor * _clamp(math.log10(1 + best) / math.log10(1 + full))
    return None


def _demand(observations):
    changes = [analysis.growth(points) for points in
               analysis.series(observations, DEMAND_METRICS).values()]
    changes = [c for c in changes if c is not None]
    return _clamp(median(changes)) if changes else None


def _marketplace(observations):
    latest = {}
    for o in sorted(observations, key=lambda x: x.period_end):
        if o.metric in MARKETPLACE_METRICS and o.status != "inferred":
            latest[o.metric] = o.value
    parts = []
    if "sales_rank" in latest:
        parts.append(_clamp(1 - math.log10(latest["sales_rank"]) / 6))
    if "sell_through_rate" in latest:
        parts.append(_clamp(latest["sell_through_rate"] / 60))
    if "rating" in latest and "review_count" in latest:
        parts.append(latest["rating"] / 5
                     * _clamp(math.log10(1 + latest["review_count"]) / 3.7))
    return mean(parts) if parts else None


def confirming_sources(observations) -> set:
    wanted = SALES_METRICS + DEMAND_METRICS + MARKETPLACE_METRICS
    return {o.origin or o.source for o in observations
            if o.metric in wanted and o.status != "inferred"}


def _competition(observations):
    count = analysis.competition(observations)["reported_count"]
    if count is None:
        return None
    return 1 - _clamp(math.log10(1 + count["value"]) / 4)


def _consistency(observations):
    usable = [p for p in analysis.series(observations, DEMAND_METRICS + SALES_METRICS).values()
              if len(p) >= 4]
    if not usable:
        return None
    values = [v for _, v, _ in max(usable, key=len)]
    return _clamp(1 - pstdev(values) / mean(values)) if mean(values) > 0 else None


def confidence(observations, publishers=(), today=None) -> EvidenceConfidence:
    real = [o for o in observations if o.status != "inferred"]
    origins = {o.origin or o.source for o in real}
    verified = sum(o.status == "verified" for o in observations)
    fresh = sum({"fresh": 1.0, "aging": 0.5, "stale": 0.0}[o.freshness(today)] for o in real)
    parts = {
        # a publication naming a product is worth far less than a data source
        "independence": round(45 * min(len(origins), 4) / 4) if origins
                        else 5 * min(len(publishers), 3),
        "verified_share": round(35 * verified / len(observations)) if observations else 0,
        "freshness": round(20 * fresh / len(real)) if real else 0,
    }
    total = sum(parts.values())
    level = "high" if total >= 70 else "medium" if total >= 40 else "low"
    return EvidenceConfidence(total, level, parts)


def score(product_key: str, observations: list, market: str = "US",
          today=None, publishers=(), members=None) -> OpportunityScore:
    """Score one product, or a product type when `members` lists its products."""

    keys = set(members or [product_key])
    rows = [o for o in observations
            if o.product_key in keys and o.market == market.upper()]
    publishers = set(publishers)
    sources = confirming_sources(rows)
    cross = {1: 0, 2: 8, 3: 12}.get(len(sources), 15) if sources else \
        MENTION_POINTS.get(len(publishers), 10)
    # Figures belong to one product; a group takes its best-supported member.
    def best(measure):
        values = [measure([o for o in rows if o.product_key == k]) for k in keys]
        return max((v for v in values if v is not None), default=None)
    sales = best(_sales)
    # one marketplace is not the market
    sold_in = {o.origin or o.source for o in rows
               if o.metric in SALES_METRICS and o.status != "inferred"}
    if sales is not None and len(sold_in) == 1:
        sales = min(sales, ONE_MARKET_SHARE)
    measured = {
        "sales_evidence": sales,
        "demand_growth": best(_demand),
        "marketplace_performance": best(_marketplace),
        "cross_source_confirmation": cross / 15 if sources or publishers else None,
        "competition_saturation": best(_competition),
        "seasonality_consistency": best(_consistency),
    }
    components = {name: {"points": round((value or 0) * WEIGHTS[name], 1),
                         "max": WEIGHTS[name], "has_data": value is not None}
                  for name, value in measured.items()}
    missing = [name for name, c in components.items() if not c["has_data"]]

    verified_sales = any(o.metric in SALES_METRICS and o.status == "verified" for o in rows)
    if verified_sales:
        status = "verified_sales"
    elif len(sources) >= 2:
        status = "evidence_backed"
    else:
        status = "unverified_discovery_candidate"

    risks = []
    if not verified_sales:
        risks.append("No verified sales evidence.")
    if len(sources) == 1:
        risks.append("Only one source has data.")
    if len(sold_in) == 1:
        risks.append("Sales figures cover one source only, not the market.")
    if rows and all(o.freshness(today) == "stale" for o in rows):
        risks.append("All evidence is older than 90 days.")
    if measured["demand_growth"] == 0:
        risks.append("Search demand is flat or falling.")
    if analysis.competition(rows)["saturation"] == "high":
        risks.append("The market looks saturated.")
    if measured["seasonality_consistency"] is not None and \
            len({o.period_end[:7] for o in rows}) < 12:
        risks.append("Less than 12 months of history: seasonality is unknown.")

    earned = sum(c["points"] for c in components.values())
    possible = sum(c["max"] for c in components.values() if c["has_data"])
    cap = UNVERIFIED_CAP if status == "unverified_discovery_candidate" else 100.0
    total = round(min(cap, 100 * earned / possible), 1) if possible else 0.0
    low = round(min(cap, earned), 1)
    high = round(min(cap, earned + 100 - possible), 1)
    # mentions alone fill only part of the confirmation component
    completeness = possible - (5 if publishers and not sources else 0)
    strong = len(sources) >= 2 and len(sold_in) >= 2 and total >= 60

    if not possible:
        why = "Nothing could be measured."
    elif not rows:
        why = (f"Named by {len(publishers)} separate publication(s): "
               f"{earned:g} of {possible} measurable points. No sales, demand, price "
               "or competition data.")
    else:
        why = ", ".join(f"{n.replace('_', ' ')} {c['points']:g}/{c['max']}"
                        for n, c in components.items() if c["has_data"])
        why = f"{earned:g} of {possible} measurable points ({why})."
    if possible and 100 * earned / possible > cap:
        why += f" Capped at {cap:g} because nothing is verified."
    return OpportunityScore(product_key, market.upper(), total, components, status,
                            confidence(rows, publishers, today), missing, risks,
                            low, high, completeness, strong, why)
