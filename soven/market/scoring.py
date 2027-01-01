"""The 100-point opportunity score, and evidence confidence kept separate.

A component with no data scores 0 and is listed as missing: nothing is
assumed. Inferred values never score. Search demand is never sales.

    sales evidence            30  units (else USD revenue) per 30 days, log scale
                                  to 10,000 units or $250,000; estimates count half
    demand growth             20  median growth across series; +100% or more is full
    marketplace performance   15  average of sales rank, sell-through, reviews
    cross-source confirmation 15  sources with sales, demand or marketplace data:
                                  2 = 8, 3 = 12, 4+ = 15
    competition/saturation    10  fewer listings or sellers scores higher
    seasonality/consistency   10  steadiness over 4+ periods
"""

import math
from statistics import mean, median, pstdev

from soven.market import analysis
from soven.market.models import (DEMAND_METRICS, MARKETPLACE_METRICS, SALES_METRICS,
                                 EvidenceConfidence, OpportunityScore)

WEIGHTS = {"sales_evidence": 30, "demand_growth": 20, "marketplace_performance": 15,
           "cross_source_confirmation": 15, "competition_saturation": 10,
           "seasonality_consistency": 10}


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
    return {o.source for o in observations if o.metric in wanted and o.status != "inferred"}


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


def confidence(observations, components, today=None) -> EvidenceConfidence:
    real = [o for o in observations if o.status != "inferred"]
    sources = {o.source for o in real}
    verified = sum(o.status == "verified" for o in observations)
    fresh = sum({"fresh": 1.0, "aging": 0.5, "stale": 0.0}[o.freshness(today)] for o in real)
    measured = sum(c["has_data"] for c in components.values())
    parts = {
        "independent_sources": round(35 * min(len(sources), 4) / 4),
        "verified_share": round(30 * verified / len(observations)) if observations else 0,
        "freshness": round(20 * fresh / len(real)) if real else 0,
        "completeness": round(15 * measured / len(components)),
    }
    score = sum(parts.values())
    level = "high" if score >= 70 else "medium" if score >= 40 else "low"
    return EvidenceConfidence(score, level, parts)


def score(product_key: str, observations: list, market: str = "US",
          today=None) -> OpportunityScore:
    rows = [o for o in observations
            if o.product_key == product_key and o.market == market.upper()]
    sources = confirming_sources(rows)
    cross = {0: 0, 1: 0, 2: 8 / 15, 3: 12 / 15}.get(len(sources), 1.0)
    measured = {
        "sales_evidence": _sales(rows),
        "demand_growth": _demand(rows),
        "marketplace_performance": _marketplace(rows),
        "cross_source_confirmation": cross if sources else None,
        "competition_saturation": _competition(rows),
        "seasonality_consistency": _consistency(rows),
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
    if rows and all(o.freshness(today) == "stale" for o in rows):
        risks.append("All evidence is older than 90 days.")
    if measured["demand_growth"] is not None and measured["demand_growth"] == 0:
        risks.append("Search demand is flat or falling.")
    if analysis.competition(rows)["saturation"] == "high":
        risks.append("The market looks saturated.")
    if measured["seasonality_consistency"] is not None and \
            len({o.period_end[:7] for o in rows}) < 12:
        risks.append("Less than 12 months of history: seasonality is unknown.")

    total = round(sum(c["points"] for c in components.values()), 1)
    return OpportunityScore(product_key, market.upper(), total, components, status,
                            confidence(rows, components, today), missing, risks)
