"""Nothing consequential happens without the owner's approval of exactly that."""

import pytest

from soven.commerce import approvals as gate
from soven.commerce.errors import (ApprovalError, CommerceError, InvalidTransition,
                                   SensitiveData)

PRICE = dict(action=gate.CHANGE_PRICE, entity_type="product", entity_id=1,
             payload={"from": 1999, "to": 2499})


def ask(manager, **changes):
    return manager.approvals.request(summary="Raise the price", requested_by="agent:store",
                                     **{**PRICE, **changes})


def denials(manager):
    return [r for r in manager.audit.history() if r["outcome"] == "denied"]


def test_every_action_the_owner_listed_is_gated():
    assert gate.GATED_ACTIONS == {
        "publish_product", "change_price", "spend_money", "place_supplier_order",
        "issue_refund", "change_supplier", "change_storefront"}


def test_approve_then_use_once(manager):
    request = ask(manager)
    manager.approvals.approve(request["id"], manager.owner)
    used = manager.approvals.consume(request["id"], used_by="agent:store", **PRICE)
    assert used["status"] == "used"
    with pytest.raises(ApprovalError):
        manager.approvals.consume(request["id"], used_by="agent:store", **PRICE)
    assert len(denials(manager)) == 1


@pytest.mark.parametrize("decision", [None, "reject"])
def test_unapproved_is_refused(manager, decision):
    request = ask(manager)
    if decision:
        manager.approvals.reject(request["id"], manager.owner)
    with pytest.raises(PermissionError):
        manager.approvals.consume(request["id"], used_by="agent:store", **PRICE)


@pytest.mark.parametrize("changes", [
    {"payload": {"from": 1999, "to": 9999}}, {"entity_id": 2},
    {"action": gate.PUBLISH_PRODUCT}, {"amount_cents": 5}])
def test_approval_covers_only_that_exact_action(manager, changes):
    request = ask(manager)
    manager.approvals.approve(request["id"], manager.owner)
    with pytest.raises(ApprovalError):
        manager.approvals.consume(request["id"], used_by="agent:store", **{**PRICE, **changes})
    assert manager.approvals.get(request["id"])["status"] == "approved"


@pytest.mark.parametrize("actor", ["agent:store", "system", "", "Owner", "owner"])
def test_only_the_owner_decides(manager, actor):
    request = ask(manager)
    with pytest.raises(ApprovalError):
        manager.approvals.approve(request["id"], actor)
    assert manager.approvals.get(request["id"])["status"] == "pending"


@pytest.mark.parametrize("approve_first", [True, False])
def test_requests_and_approvals_expire(manager, clock, approve_first):
    request = ask(manager)
    if approve_first:
        manager.approvals.approve(request["id"], manager.owner)
    clock.forward(hours=73)
    with pytest.raises(ApprovalError):
        manager.approvals.consume(request["id"], used_by="agent:store", **PRICE)
    assert manager.approvals.list("pending") == []
    assert manager.approvals.get(request["id"])["status"] == "expired"
    assert ask(manager)["id"] != request["id"]


def test_asking_twice_makes_one_request(manager):
    assert ask(manager)["id"] == ask(manager)["id"]
    assert len(manager.approvals.list()) == 1


def test_a_decision_is_final(manager):
    request = ask(manager)
    manager.approvals.reject(request["id"], manager.owner)
    with pytest.raises(ApprovalError):
        manager.approvals.approve(request["id"], manager.owner)


def test_money_needs_an_amount_within_the_limit(manager):
    refund = dict(action=gate.ISSUE_REFUND, entity_type="order", entity_id=1, payload={})
    with pytest.raises(ValueError):
        ask(manager, **refund)
    with pytest.raises(ApprovalError):
        ask(manager, **refund, amount_cents=10_001)
    assert ask(manager, **refund, amount_cents=10_000)["status"] == "pending"


def test_requests_cannot_hold_customer_details(manager):
    with pytest.raises(SensitiveData):
        ask(manager, payload={"email": "jane@example.com"})


def test_pause_blocks_approved_actions(manager, make_manager):
    request = ask(manager)
    manager.approvals.approve(request["id"], manager.owner)
    paused = make_manager(paused=True)
    with pytest.raises(ApprovalError):
        paused.approvals.consume(request["id"], used_by="agent:store", **PRICE)


# ---------- supplier orders ----------

def test_supplier_order_needs_approval(manager, ready_order):
    order, supplier = ready_order
    with pytest.raises(ApprovalError):
        manager.store.create_fulfillment(order, supplier, 1500, "nope", "agent:orders")
    request = manager.store.request_fulfillment(order, supplier, 1500, "agent:orders")
    with pytest.raises(ApprovalError):
        manager.store.create_fulfillment(order, supplier, 1500, request["id"], "agent:orders")
    assert manager.store.counts()["fulfillments"] == 0
    assert len(denials(manager)) == 2          # refusals survive the rollback
    with pytest.raises(InvalidTransition):
        manager.store.move_order(order, "submitted", "agent:orders")


def test_supplier_order_is_created_once(manager, ready_order):
    order, supplier = ready_order
    request = manager.store.request_fulfillment(order, supplier, 1500, "agent:orders")
    manager.approvals.approve(request["id"], manager.owner)
    args = (order, supplier, 1500, request["id"], "agent:orders")
    first, created = manager.store.create_fulfillment(*args)
    again, repeated = manager.store.create_fulfillment(*args)
    assert (created, repeated) == (True, False) and first["id"] == again["id"]
    with pytest.raises(CommerceError):
        manager.store.create_fulfillment(order, supplier, 9900, request["id"], "agent:orders")
    assert manager.store.counts()["fulfillments"] == 1
    assert manager.store.move_order(order, "submitted", "agent:orders")["status"] == "submitted"


def test_a_higher_cost_needs_a_new_approval(manager, ready_order):
    order, supplier = ready_order
    request = manager.store.request_fulfillment(order, supplier, 1500, "agent:orders")
    manager.approvals.approve(request["id"], manager.owner)
    with pytest.raises(ApprovalError):
        manager.store.create_fulfillment(order, supplier, 1600, request["id"], "agent:orders")


def test_a_crash_gives_the_approval_back(manager, ready_order, monkeypatch):
    order, supplier = ready_order
    request = manager.store.request_fulfillment(order, supplier, 1500, "agent:orders")
    manager.approvals.approve(request["id"], manager.owner)
    record = manager.audit.record

    def crash(actor, action, *args, **details):
        if action == "fulfillment.create":
            raise RuntimeError("disk full")
        record(actor, action, *args, **details)

    monkeypatch.setattr(manager.audit, "record", crash)
    with pytest.raises(RuntimeError):
        manager.store.create_fulfillment(order, supplier, 1500, request["id"], "agent:orders")
    assert manager.approvals.get(request["id"])["status"] == "approved"
    assert manager.store.counts()["fulfillments"] == 0


def test_candidate_suppliers_get_no_orders(manager, ready_order):
    other = manager.store.add_supplier("Unvetted", "mock", "agent:test")
    with pytest.raises(CommerceError):
        manager.store.create_fulfillment(ready_order[0], other["id"], 1, "x", "agent:orders")
