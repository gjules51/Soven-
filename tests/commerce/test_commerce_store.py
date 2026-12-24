"""Orders, offers, stock and the money ledger."""

import sqlite3

import pytest

from soven.commerce import states
from soven.commerce.errors import CommerceError, InvalidTransition

ITEMS = [{"sku": "A", "title": "Thing", "quantity": 1, "unit_price_cents": 1000}]


def new_order(manager, clock, external_id="1"):
    return manager.store.add_order("shopify", external_id, ITEMS, 1000, clock(), "agent:orders")


def test_same_order_twice_is_stored_once(manager, clock):
    first, created = new_order(manager, clock)
    second, repeated = new_order(manager, clock)
    assert (created, repeated) == (True, False)
    assert first == second and len(first["items"]) == 1


def test_a_bad_item_leaves_no_half_order(manager, clock):
    bad = ITEMS + [{**ITEMS[0], "quantity": 0}]
    with pytest.raises(sqlite3.IntegrityError):
        manager.store.add_order("shopify", "9", bad, 1000, clock(), "agent:orders")
    assert manager.store.counts()["orders"] == 0


def test_steps_cannot_be_skipped(manager, clock):
    order = new_order(manager, clock)[0]
    for target in ("submitted", "shipped", "delivered", "awaiting_approval", "nonsense"):
        with pytest.raises(InvalidTransition):
            manager.store.move_order(order["id"], target, "agent:orders")


def test_attention_returns_to_where_it_was(manager, clock):
    order = new_order(manager, clock)[0]["id"]
    move = manager.store.move_order
    move(order, "validated", "agent:orders")
    with pytest.raises(ValueError):
        move(order, "needs_attention", "agent:orders")          # needs a reason
    move(order, "needs_attention", "agent:orders", "Supplier is out of stock")
    assert "out of stock" in " ".join(manager.status()["attention"])
    with pytest.raises(InvalidTransition):
        move(order, "awaiting_approval", "agent:orders")
    assert move(order, "validated", "agent:orders")["attention_reason"] == ""


def test_finished_orders_stay_finished():
    assert states.allowed_next("delivered") == set() == states.allowed_next("cancelled")
    assert "cancelled" not in states.allowed_next("needs_attention", "shipped")


def test_verified_offers_need_a_time_and_a_source(manager, clock):
    store = manager.store
    product = store.add_product("A", "Thing", "agent:x")["id"]
    supplier = store.add_supplier("S", "mock", "agent:x")["id"]
    with pytest.raises(ValueError):
        store.add_offer(product, supplier, "S1", "verified", "price list", "agent:x", 500)
    with pytest.raises(ValueError):
        store.add_offer(product, supplier, "S1", "estimate", " ", "agent:x", 500)
    with pytest.raises(ValueError):
        store.add_offer(product, supplier, "S1", "certain", "x", "agent:x", 500)
    offer = store.add_offer(product, supplier, "S1", "verified", "price list", "agent:x", 500,
                            checked_at=clock())
    assert offer["shipping_cents"] is None         # unknown is not free


def test_mock_data_stays_in_mock_mode(make_manager, tmp_path):
    manager = make_manager(mode="sandbox", database_path=tmp_path / "sandbox.db")
    product = manager.store.add_product("A", "Thing", "agent:x")["id"]
    with pytest.raises(ValueError):
        manager.store.record_stock(product, 5, "mock", "mock supplier")


def test_unknown_stock_is_not_zero(manager):
    product = manager.store.add_product("A", "Thing", "agent:x")["id"]
    assert manager.store.record_stock(product, None, "estimate", "x")["quantity"] is None
    with pytest.raises(ValueError):
        manager.store.record_stock(product, -1, "estimate", "x")


def test_money_counts_once_and_is_permanent(manager, clock):
    args = ("sale", 4998, "shopify", "order-1", "verified", clock(), "agent:finance")
    assert manager.store.record_money(*args)[1] is True
    assert manager.store.record_money(*args)[1] is False
    with pytest.raises(CommerceError):
        manager.store.record_money("sale", 1, *args[2:])
    with pytest.raises(sqlite3.IntegrityError):
        with manager.db.transaction() as c:
            c.execute("UPDATE financial_transactions SET amount_cents = 1")
    with pytest.raises(ValueError):
        manager.store.record_money("profit", 1, *args[2:])
