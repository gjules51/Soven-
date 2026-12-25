"""
Product research: which products are worth selling, from whom, at what price.

Rules that keep it honest:
    - every figure is stored with where it came from; nothing is filled in
    - if a needed figure is missing the answer is "insufficient_data", not a guess
    - a result is only as trustworthy as its weakest figure, and says so
    - the score orders ideas for a person to look at; it doesn't predict sales
"""

import json
from dataclasses import asdict, dataclass, replace
from datetime import timedelta

from soven.commerce.clock import parse, stamp, utc_now
from soven.commerce.errors import NotFound
from soven.commerce.profit import Assumptions, ending_99, order_profit, price_for_margin

# name: (belongs to, lowest, highest)
SIGNALS = {
    "market_price": ("product", 1, 10_000_000),   # cents
    "demand": ("product", 0, 100),
    "competition": ("product", 0, 100),           # higher = more crowded
    "product_quality": ("product", 0, 100),
    "return_rate": ("product", 0, 10_000),        # basis points
    "reliability": ("supplier", 0, 100),
}
NEEDED = ("market_price", "demand", "competition", "product_quality", "return_rate")
TRUST = ("verified", "estimate", "mock")          # best to worst

PROMISING, BORDERLINE, REJECT, INSUFFICIENT = (
    "promising", "borderline", "reject", "insufficient_data")

CATEGORIES = {
    "microfiber": "Microfiber Cleaning",
    "mops": "Mops and Pads",
    "organizers": "Under-Sink Organizers",
    "brushes": "Dish and Cleaning Brushes",
    "appliances": "Small Appliances",
}
ELECTRICAL = {"appliances"}


@dataclass(frozen=True)
class Rules:
    """Judgement calls, kept in one place to argue about and change."""

    target_margin_bp: int = 1_500       # aim to keep 15% after everything
    minimum_margin_bp: int = 1_000      # below 10%, one bad week is a loss
    full_marks_margin_bp: int = 2_500
    minimum_reliability: int = 70
    longest_delivery_days: int = 14
    offer_stale_after: timedelta = timedelta(days=7)
    promising_score: int = 60
    # out of 100
    weights: tuple = (("margin", 35), ("demand", 20), ("competition", 15),
                      ("product_quality", 10), ("return_risk", 10), ("reliability", 10))


def weakest(qualities) -> str:
    return max(qualities, key=TRUST.index)


class ProductResearch:

    def __init__(self, db, audit, store, clock=utc_now, assumptions=Assumptions(), rules=Rules()):
        self.db, self.audit, self.store, self.clock = db, audit, store, clock
        self.assumptions, self.rules = assumptions, rules

    # ---------- figures ----------

    def note_signal(self, name: str, value: int, quality: str, source: str,
                    product_id: int | None = None, supplier_id: int | None = None) -> bool:
        """Record a figure and its source. False if that is already the latest."""

        if name not in SIGNALS:
            raise ValueError(f"Unknown figure: {name}")
        owner, low, high = SIGNALS[name]
        if (product_id is not None, supplier_id is not None) != (owner == "product",
                                                                owner == "supplier"):
            raise ValueError(f"{name} belongs to one {owner}.")
        if type(value) is not int or not low <= value <= high:
            raise ValueError(f"{name} must be a whole number from {low} to {high}.")
        self.store.check_quality(quality)
        if not source.strip():
            raise ValueError("Say where the figure came from.")
        last = self.signal(name, product_id, supplier_id)
        if last and (last["value"], last["quality"], last["source"]) == (value, quality, source):
            return False
        with self.db.transaction() as c:
            c.execute("INSERT INTO research_signals (product_id, supplier_id, name, value, quality, "
                      "source, noted_at) VALUES (?,?,?,?,?,?,?)",
                      (product_id, supplier_id, name, value, quality, source, stamp(self.clock())))
        return True

    def signal(self, name: str, product_id=None, supplier_id=None) -> dict | None:
        return self.db.one("SELECT * FROM research_signals WHERE name = ? AND product_id IS ? "
                           "AND supplier_id IS ? ORDER BY id DESC LIMIT 1",
                           (name, product_id, supplier_id))

    # ---------- comparing suppliers ----------

    def compare(self, product_id: int) -> list[dict]:
        """Each supplier's latest offer, usable ones first, then by total cost.
        "problems" says why an offer can't be used."""

        self.store.product(product_id)
        latest = {}
        for offer in self.store.offers(product_id):        # newest first
            latest.setdefault(offer["supplier_id"], offer)
        rows = [self._judge(offer) for offer in latest.values()]
        return sorted(rows, key=lambda r: (bool(r["problems"]), r["landed_cents"] is None,
                                           r["landed_cents"] or 0, -(r["reliability"] or 0)))

    def _judge(self, offer: dict) -> dict:
        rules, supplier = self.rules, self.store.supplier(offer["supplier_id"])
        reliability = self.signal("reliability", supplier_id=supplier["id"])
        stock = self.store.stock(offer["product_id"], supplier["id"])
        unit, shipping, days = (offer["unit_cost_cents"], offer["shipping_cents"],
                                offer["delivery_days"])
        problems = []
        if unit is None:
            problems.append("product cost unknown")
        if shipping is None:
            problems.append("shipping cost unknown")
        if stock is None or stock["quantity"] is None:
            problems.append("stock unknown")
        elif stock["quantity"] == 0:
            problems.append("out of stock")
        if days is None:
            problems.append("delivery time unknown")
        elif days > rules.longest_delivery_days:
            problems.append(f"slow ({days} days)")
        if reliability is None:
            problems.append("reliability unknown")
        elif reliability["value"] < rules.minimum_reliability:
            problems.append(f"unreliable ({reliability['value']}/100)")
        if supplier["status"] == "suspended":
            problems.append("supplier suspended")
        if self.clock() - parse(offer["checked_at"] or offer["created_at"]) > rules.offer_stale_after:
            problems.append("price is out of date")
        return {
            "offer_id": offer["id"], "supplier_id": supplier["id"], "supplier": supplier["name"],
            "unit_cost_cents": unit, "shipping_cents": shipping,
            "landed_cents": None if None in (unit, shipping) else unit + shipping,
            "delivery_days": days, "stock": stock["quantity"] if stock else None,
            "reliability": reliability["value"] if reliability else None,
            "quality": weakest([offer["quality"]] + [s["quality"] for s in (reliability, stock) if s]),
            "problems": problems,
        }

    # ---------- evaluating a product ----------

    def evaluate(self, product_id: int, actor: str) -> dict:
        """Judge one product at the market price with its best supplier."""

        product, rules = self.store.product(product_id), self.rules
        figures = {n: self.signal(n, product_id=product_id) for n in NEEDED}
        offers = self.compare(product_id)
        usable = [o for o in offers if not o["problems"]]
        best = usable[0] if usable else None
        result = {
            "sku": product["sku"], "supplier": best and best["supplier"],
            "missing": [n for n, f in figures.items() if f is None],
            "reasons": [], "conditions": [], "score": None, "profit": None,
            "lowest_price_cents": None,
            "basis": weakest(["estimate"]        # the cost assumptions are always estimates
                             + [f["quality"] for f in figures.values() if f]
                             + ([best["quality"]] if best else [])),
        }
        if product["category"] in ELECTRICAL:
            result["conditions"].append("Electrical: get proof of UL or ETL safety listing and "
                                        "check liability insurance before selling.")
        if not offers:
            result["missing"].append("supplier offer")
        elif best is None:
            # Unknown or old figures are missing information; the rest is a real "no".
            if any("unknown" in p or "out of date" in p for o in offers for p in o["problems"]):
                result["missing"].append("a complete supplier offer")
            result["reasons"] += [f"{o['supplier']}: {', '.join(o['problems'])}" for o in offers]
        if result["missing"]:
            result["verdict"] = INSUFFICIENT
        elif best is None:
            result["verdict"] = REJECT
        else:
            self._weigh(result, figures, best)
        return self._save(product_id, best, result, actor)

    def _weigh(self, result, figures, best) -> None:
        rules = self.rules
        value = {name: figure["value"] for name, figure in figures.items()}
        costs = replace(self.assumptions, return_rate_bp=value["return_rate"])
        profit = order_profit(ending_99(value["market_price"]), best["unit_cost_cents"],
                              best["shipping_cents"], costs)
        margin = profit["contribution_margin_bp"]
        marks = {
            "margin": max(0, min(100, margin * 100 // rules.full_marks_margin_bp)),
            "demand": value["demand"],
            "competition": 100 - value["competition"],
            "product_quality": value["product_quality"],
            "return_risk": max(0, 100 - value["return_rate"] // 15),   # 15% returned = 0
            "reliability": best["reliability"],
        }
        score = sum(marks[name] * weight for name, weight in rules.weights) // 100
        result.update(profit=profit, marks=marks, score=score,
                      lowest_price_cents=price_for_margin(
                          best["unit_cost_cents"], best["shipping_cents"],
                          rules.target_margin_bp, costs))
        if profit["contribution_cents"] <= 0:
            result["verdict"] = REJECT
            result["reasons"].append("Loses money on every order at the market price.")
        elif margin < rules.minimum_margin_bp:
            result["verdict"] = REJECT
            result["reasons"].append(f"Keeps only {margin / 100:.1f}% after costs; the minimum is "
                                     f"{rules.minimum_margin_bp / 100:.0f}%.")
        elif margin < rules.target_margin_bp or score < rules.promising_score:
            result["verdict"] = BORDERLINE
            result["reasons"].append("Profitable, but the margin or the other scores are thin.")
        else:
            result["verdict"] = PROMISING
            result["reasons"].append("Clears the margin target at the market price.")

    def _save(self, product_id, best, result, actor) -> dict:
        details = {**result, "assumptions": asdict(self.assumptions)}
        with self.db.transaction() as c:
            c.execute("INSERT INTO product_evaluations (product_id, offer_id, verdict, score, basis, "
                      "details, created_at) VALUES (?,?,?,?,?,?,?)",
                      (product_id, best and best["offer_id"], result["verdict"], result["score"],
                       result["basis"], json.dumps(details, sort_keys=True), stamp(self.clock())))
            self.audit.record(actor, "research.evaluate", "product", product_id,
                              verdict=result["verdict"], score=result["score"],
                              basis=result["basis"])
        return result

    def latest(self, product_id: int) -> dict:
        row = self.db.one("SELECT * FROM product_evaluations WHERE product_id = ? "
                          "ORDER BY id DESC LIMIT 1", (product_id,))
        if row is None:
            raise NotFound(f"Product {product_id} hasn't been evaluated.")
        return json.loads(row["details"])

    def ranking(self) -> list[dict]:
        """Latest result of every evaluated product, best first."""

        order = (PROMISING, BORDERLINE, REJECT, INSUFFICIENT)
        found = [self.latest(r["product_id"]) for r in
                 self.db.query("SELECT DISTINCT product_id FROM product_evaluations")]
        return sorted(found, key=lambda r: (order.index(r["verdict"]), -(r["score"] or 0), r["sku"]))
