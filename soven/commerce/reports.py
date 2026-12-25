"""Plain-text tables for the command line."""

import json

from soven.commerce.profit import percent
from soven.commerce.research import INSUFFICIENT

SIMULATED = "SIMULATED DATA: invented for testing. Don't make buying decisions from it."


def dollars(cents) -> str:
    if cents is None:
        return "?"
    return f"{'-' if cents < 0 else ''}${abs(cents) // 100:,}.{abs(cents) % 100:02d}"


def table(headers, rows) -> str:
    rows = [[str(c) for c in row] for row in rows]
    widths = [max(len(r[i]) for r in [headers, *rows]) for i in range(len(headers))]
    return "\n".join("  ".join(c.ljust(w) for c, w in zip(r, widths)).rstrip()
                     for r in [headers, ["-" * w for w in widths], *rows])


def banner(basis) -> str:
    return f"{SIMULATED}\n\n" if basis == "mock" else ""


def ranking(results) -> str:
    if not results:
        return "Nothing has been evaluated yet. Try: simulate"
    rows = []
    for r in results:
        p = r["profit"] or {}
        rows.append([r["sku"], r["verdict"], "-" if r["score"] is None else r["score"],
                     dollars(p.get("price_cents")), percent(p.get("gross_margin_bp")),
                     dollars(p.get("contribution_cents")), percent(p.get("contribution_margin_bp")),
                     r["supplier"] or "-"])
    notes = []
    for r in results:
        extra = r["reasons"] if r["verdict"] != INSUFFICIENT else [
            f"Missing: {', '.join(r['missing'])}."]
        notes.append(f"{r['sku']}: " + " ".join(extra + r["conditions"]))
    basis = "mock" if any(r["basis"] == "mock" for r in results) else "estimate"
    return (banner(basis) + table(["PRODUCT", "VERDICT", "SCORE", "PRICE", "GROSS", "KEPT/ORDER",
                                   "KEPT", "SUPPLIER"], rows)
            + "\n\nKEPT = after product, shipping, payment fee, returns and advertising."
              "\n\n" + "\n".join(notes))


def comparison(product, offers) -> str:
    if not offers:
        return f"No supplier offers for {product['sku']}."
    rows = [[o["supplier"], dollars(o["unit_cost_cents"]), dollars(o["shipping_cents"]),
             dollars(o["landed_cents"]), "?" if o["delivery_days"] is None else f"{o['delivery_days']} days",
             "?" if o["stock"] is None else o["stock"],
             "?" if o["reliability"] is None else o["reliability"],
             ", ".join(o["problems"]) or "usable"] for o in offers]
    basis = "mock" if any(o["quality"] == "mock" for o in offers) else ""
    return (banner(basis) + f"{product['sku']}  {product['title']}\n\n"
            + table(["SUPPLIER", "PRODUCT", "SHIPPING", "TOTAL", "DELIVERY", "STOCK",
                     "RELIABILITY", "RESULT"], rows))


def profit(p, lowest, target_bp) -> str:
    lines = [("Price", p["price_cents"]), ("Product", -p["product_cents"]),
             ("Shipping", -p["shipping_cents"]), ("= Gross profit", p["gross_profit_cents"]),
             ("Payment fee", -p["payment_fee_cents"]), ("Expected returns", -p["returns_cents"]),
             ("Advertising", -p["ad_cost_cents"]), ("= Kept per order", p["contribution_cents"])]
    out = "\n".join(f"{name:<18}{dollars(cents):>10}" for name, cents in lines)
    orders = p["orders_to_cover_fixed"]
    return (f"{out}\n\nGross margin {percent(p['gross_margin_bp'])}, kept "
            f"{percent(p['contribution_margin_bp'])}.\n"
            f"Advertising must stay under {dollars(max(0, p['before_ads_cents']))} per order to "
            "avoid a loss.\n"
            + (f"Price needed to keep {percent(target_bp)}: {dollars(lowest)}.\n" if lowest
               else f"No price keeps {percent(target_bp)} with these costs.\n")
            + (f"Orders a month to cover the Shopify plan: {orders}." if orders
               else "At this price no number of orders covers the Shopify plan."))


def drafts(items) -> str:
    if not items:
        return "No drafts yet. Try: simulate"
    basis = "mock" if any(d["basis"] == "mock" for d in items) else ""
    return banner(basis) + table(
        ["ID", "KIND", "NAME", "VERSION", "STILL TO DO"],
        [[d["id"], d["kind"], d["name"], d["version"], len(d["to_do"])] for d in items])


def draft(d) -> str:
    return (banner(d["basis"]) + f"{d['kind']} {d['name']} (version {d['version']}, NOT PUBLISHED)\n\n"
            + json.dumps(d["body"], indent=2, ensure_ascii=False)
            + "\n\nBefore this could go live:\n" + "\n".join(f"  - {t}" for t in d["to_do"]))
