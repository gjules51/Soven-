"""Profit, suppliers and product research."""

import pytest

from soven.commerce import simulated, simulation
from soven.commerce.errors import CommerceError
from soven.commerce.profit import (Assumptions, ending_99, order_profit, price_for_margin, share)
from soven.commerce.research import BORDERLINE, INSUFFICIENT, PROMISING, REJECT
from soven.commerce.suppliers import NotSupported, mock_suppliers

GOOD = {"market_price": 2500, "demand": 80, "competition": 40, "product_quality": 80,
        "return_rate": 400}


# ---------- profit ----------

def test_every_cost_is_counted():
    a = Assumptions(ad_cost_cents=800, return_rate_bp=500, return_handling_cents=700)
    p = order_profit(2499, 520, 480, a)
    assert p["gross_profit_cents"] == 1499
    assert p["payment_fee_cents"] == 72 + 30          # 2.9% of 24.99 = 72.47
    assert p["returns_cents"] == 125 + 35             # 5% of the refund and of the handling
    assert p["before_ads_cents"] == 1499 - 102 - 160
    assert p["contribution_cents"] == p["before_ads_cents"] - 800 == 437
    assert p["contribution_margin_bp"] == 1748
    assert p["orders_to_cover_fixed"] == 9            # 39.00 / 4.37 rounded up


def test_a_healthy_gross_margin_can_still_lose_money():
    p = order_profit(1499, 310, 410)
    assert p["gross_margin_bp"] > 5_000 and p["contribution_cents"] < 0
    assert p["orders_to_cover_fixed"] is None


@pytest.mark.parametrize("unit, shipping, target", [
    (520, 480, 1500), (1, 0, 0), (1890, 760, 2500), (99999, 12345, 5000), (333, 333, 777)])
def test_price_for_margin_is_the_lowest_that_works(unit, shipping, target):
    price = price_for_margin(unit, shipping, target)
    assert order_profit(price, unit, shipping)["contribution_margin_bp"] >= target
    assert order_profit(price - 1, unit, shipping)["contribution_margin_bp"] < target


def test_impossible_margins_and_bad_numbers():
    assert price_for_margin(500, 500, 9_500) is None
    for bad in ((0, 1, 1), (2499, -1, 0), (24.99, 5, 5), (2499, None, 0)):
        with pytest.raises((ValueError, TypeError)):
            order_profit(*bad)
    with pytest.raises((ValueError, TypeError)):
        Assumptions(ad_cost_cents=8.5)
    with pytest.raises(ValueError):
        Assumptions(return_rate_bp=10_001)


def test_rounding():
    assert [share(a, 5_000) for a in (1, 2, 3)] == [1, 1, 2]
    assert [ending_99(c) for c in (50, 99, 2499, 2500, 2598, 2599)] == [50, 99, 2499, 2499, 2499, 2599]


# ---------- suppliers ----------

def test_mock_suppliers_cannot_take_orders():
    for supplier in mock_suppliers():
        assert supplier.quality == "mock" and "order" not in supplier.capabilities
        with pytest.raises(NotSupported):
            supplier.submit_order(1)
        with pytest.raises(NotSupported):
            supplier.tracking("x")


def test_sync_records_labelled_prices_once(manager, clock):
    product = manager.store.add_product("GE-MFK-12", "Kit", "t")["id"]
    result = manager.suppliers.sync("t")
    assert result["offers"] == 3 and not result["failed"] and result["unmatched"]
    offers = manager.store.offers(product)
    assert {o["quality"] for o in offers} == {"mock"}
    assert all(o["source"] == simulated.SOURCE for o in offers)
    assert {s["status"] for s in manager.db.query("SELECT status FROM suppliers")} == {"candidate"}
    assert manager.suppliers.sync("t")["offers"] == 0        # nothing changed
    clock.forward(hours=13)
    assert manager.suppliers.sync("t")["offers"] == 3        # confirmed again


def test_one_supplier_failing_does_not_stop_the_others(manager):
    product = manager.store.add_product("GE-MFK-12", "Kit", "t")["id"]
    manager.suppliers.adapters[0].failing = True
    result = manager.suppliers.sync("t")
    assert list(result["failed"]) == ["Mock Supplier A"] and result["offers"] == 2
    assert len(manager.research.compare(product)) == 2


def test_no_simulated_supplier_outside_mock_mode(make_manager):
    sandbox = make_manager(mode="sandbox")
    assert sandbox.suppliers.adapters == []
    assert sandbox.suppliers.status()["connected"] is False
    with pytest.raises(CommerceError):
        simulation.run(sandbox)
    product = sandbox.store.add_product("X", "X", "t")["id"]
    with pytest.raises(ValueError):
        sandbox.research.note_signal("demand", 5, "mock", "s", product_id=product)
    with pytest.raises(ValueError):
        sandbox.store.add_product("Y", "Y", "t", facts={"size": "1"}, facts_quality="mock")


# ---------- research ----------

@pytest.fixture
def item(manager, clock):
    """A product and a function that sets its figures and one supplier's offer."""

    product = manager.store.add_product("KIT", "Kit", "t", category="microfiber")["id"]

    def setup(name="S", reliability=90, unit=500, shipping=400, days=6, stock=10, **signals):
        for key, value in {**GOOD, **signals}.items():
            if value is not None:
                manager.research.note_signal(key, value, "estimate", "a guess", product_id=product)
        supplier = manager.store.add_supplier(name, "mock", "t")["id"]
        if reliability is not None:
            manager.research.note_signal("reliability", reliability, "estimate", "a guess",
                                         supplier_id=supplier)
        manager.store.add_offer(product, supplier, "S-1", "estimate", "a guess", "t", unit,
                                shipping, clock(), days)
        manager.store.record_stock(product, stock, "estimate", "a guess", supplier)
        return product
    return setup


def test_a_good_product(manager, item):
    result = manager.research.evaluate(item(), "t")
    assert result["verdict"] == PROMISING and result["basis"] == "estimate"
    assert result["profit"]["price_cents"] == 2499
    # The product's own return rate is used, not the general guess.
    assert result["profit"]["returns_cents"] == 100 + 28
    saved = manager.research.latest(1)
    assert saved.pop("assumptions")["ad_cost_cents"] == 800 and saved == result
    assert manager.audit.history(1)[0]["action"] == "research.evaluate"


@pytest.mark.parametrize("name", list(GOOD))
def test_a_missing_figure_is_never_guessed(manager, item, name):
    result = manager.research.evaluate(item(**{name: None}), "t")
    assert result["verdict"] == INSUFFICIENT and result["missing"] == [name]
    assert result["score"] is None and result["profit"] is None


@pytest.mark.parametrize("change, problem, verdict", [
    ({"unit": None}, "product cost unknown", INSUFFICIENT),
    ({"shipping": None}, "shipping cost unknown", INSUFFICIENT),
    ({"stock": None}, "stock unknown", INSUFFICIENT),
    ({"days": None}, "delivery time unknown", INSUFFICIENT),
    ({"reliability": None}, "reliability unknown", INSUFFICIENT),
    ({"stock": 0}, "out of stock", REJECT),
    ({"days": 15}, "slow (15 days)", REJECT),
    ({"reliability": 69}, "unreliable (69/100)", REJECT)])
def test_unusable_offers(manager, item, change, problem, verdict):
    product = item(**change)
    assert manager.research.compare(product)[0]["problems"] == [problem]
    assert manager.research.evaluate(product, "t")["verdict"] == verdict


def test_old_prices_are_not_trusted(manager, item, clock):
    product = item()
    clock.forward(days=7, minutes=1)
    assert manager.research.compare(product)[0]["problems"] == ["price is out of date"]
    assert manager.research.evaluate(product, "t")["verdict"] == INSUFFICIENT


def test_margin_decides(manager, item):
    product = item(market_price=1500)
    result = manager.research.evaluate(product, "t")
    assert result["verdict"] == REJECT and "Loses money" in result["reasons"][0]
    for price, verdict in ((2100, REJECT), (2200, BORDERLINE), (2600, PROMISING)):
        manager.research.note_signal("market_price", price, "estimate", "g", product_id=product)
        assert manager.research.evaluate(product, "t")["verdict"] == verdict, price


def test_the_cheapest_usable_supplier_wins(manager, item):
    product = item("Dear", unit=700)
    item("Cheap but slow", unit=100, days=30)
    item("Good", unit=500)
    rows = manager.research.compare(product)
    assert [r["supplier"] for r in rows] == ["Good", "Dear", "Cheap but slow"]
    assert rows[0]["landed_cents"] == 900
    assert manager.research.evaluate(product, "t")["supplier"] == "Good"


def test_only_the_latest_offer_counts(manager, item, clock):
    product = item(unit=500)
    manager.store.add_offer(product, 1, "S-1", "estimate", "g", "t", 600, 400, clock(), 6)
    rows = manager.research.compare(product)
    assert len(rows) == 1 and rows[0]["unit_cost_cents"] == 600


def test_a_result_is_as_trustworthy_as_its_weakest_figure(manager, item):
    product = item()
    manager.research.note_signal("demand", 80, "mock", "made up", product_id=product)
    assert manager.research.evaluate(product, "t")["basis"] == "mock"


def test_electrical_products_carry_a_condition(manager):
    product = manager.store.add_product("K", "Kettle", "t", category="appliances")["id"]
    assert "UL or ETL" in manager.research.evaluate(product, "t")["conditions"][0]


def test_figures_are_checked(manager, item):
    product, note = item(), manager.research.note_signal
    for args in (("demand", 101), ("demand", 5.5), ("demand", True), ("magic", 5),
                 ("reliability", 50)):
        with pytest.raises(ValueError):
            note(*args, "estimate", "s", product_id=product)
    with pytest.raises(ValueError):
        note("demand", 5, "estimate", " ", product_id=product)
    with pytest.raises(ValueError):
        note("demand", 5, "rumour", "s", product_id=product)


# ---------- everything together ----------

def test_the_simulation(manager):
    result = simulation.run(manager)
    verdicts = {r["sku"]: r["verdict"] for r in result["results"]}
    assert verdicts["GE-MFK-12"] == PROMISING
    assert verdicts["GE-PAD-4"] == REJECT
    assert verdicts["GE-KETTLE-S"] == INSUFFICIENT
    assert {r["basis"] for r in result["results"]} == {"mock"}
    listed = {d["name"] for d in result["drafts"] if d["kind"] == "listing"}
    assert listed == {s for s, v in verdicts.items() if v in (PROMISING, BORDERLINE)}

    # It buys, publishes, prices and approves nothing.
    assert {p["status"] for p in manager.store.products()} == {"draft"}
    assert all(p["price_cents"] is None for p in manager.store.products())
    for table in ("orders", "fulfillments", "financial_transactions", "approval_requests"):
        assert manager.db.query(f"SELECT * FROM {table}") == []
    assert manager.audit.verify() == []

    before = manager.store.counts()
    simulation.run(manager)
    assert manager.store.counts() == before
