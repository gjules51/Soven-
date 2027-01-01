"""Tracking previously found opportunities, demand alerts and the weekly report."""

from datetime import timedelta

from soven.market import quarantine, report, scoring
from soven.market.models import now_utc

DEMAND_ALERT_POINTS = 5     # of the 20 demand-growth points
SCORE_ALERT_POINTS = 10


def latest_scores(store) -> dict:
    latest = {}
    withheld = quarantine.load(store.folder)[1]
    for row in store.scores():
        if row["product_key"] in withheld:
            continue
        latest[(row["product_key"], row["market"])] = row
    return latest


def alerts(before: dict, after: dict) -> list:
    out = []
    for key, row in after.items():
        old = before.get(key)
        if not old:
            continue
        demand = row["components"]["demand_growth"]
        was = old["components"]["demand_growth"]
        if demand["has_data"] and was["has_data"] and \
                abs(demand["points"] - was["points"]) >= DEMAND_ALERT_POINTS:
            out.append(f"{row['name']}: demand growth points {was['points']} to {demand['points']}")
        elif abs(row["total"] - old["total"]) >= SCORE_ALERT_POINTS:
            out.append(f"{row['name']}: opportunity score {old['total']} to {row['total']}")
    return out


def tracked(store) -> list:
    return sorted(latest_scores(store).values(), key=lambda r: -r["total"])


def weekly_report(store, market: str = "US") -> dict:
    """Rescore every known product from stored history. Costs nothing."""

    catalog, history = store.load_catalog(), store.observations()
    withheld = quarantine.load(store.folder)[1]
    results = [scoring.score(key, history, market) for key in catalog.products
               if key not in withheld]
    results.sort(key=lambda r: (-r.total, -r.confidence.score))
    week_ago = (now_utc() - timedelta(days=7)).isoformat()
    baseline = {}
    for row in store.scores():
        if row["at"] <= week_ago and row["product_key"] not in withheld:
            baseline[(row["product_key"], row["market"])] = row
    current = {(r.product_key, r.market): {**r.to_dict(), "name": catalog.products[r.product_key].name}
               for r in results}
    data = {"title": "Weekly market report", "market": market.upper(),
            "generated_at": now_utc().isoformat(timespec="seconds"),
            "products": [report.product_entry(catalog.products[r.product_key], history, r)
                         for r in results],
            "alerts": alerts(baseline, current), "errors": []}
    store.save_report("weekly", report.markdown(data), data)
    return data
