"""Commerce tests run on a throwaway database, a clock they control, and no
network at all."""

import socket
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from soven.commerce.config import SECRET_NAMES, CommerceConfig
from soven.commerce.keys import OwnerSigner
from soven.commerce.manager import CommerceManager


class Clock:
    def __init__(self):
        self.now = datetime(2027, 1, 4, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.now

    def forward(self, **time):
        self.now += timedelta(**time)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("A commerce test tried to use the network.")
    monkeypatch.setattr(socket.socket, "connect", refuse)
    for name in SECRET_NAMES:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def make_manager(tmp_path, clock):
    signer = OwnerSigner.generate()

    def make(**settings):
        base = CommerceConfig(database_path=tmp_path / "commerce.db",
                              owner_public_key=signer.public_key)
        manager = CommerceManager(replace(base, **settings), clock)
        manager.owner = signer      # tests only: SOVEN never holds the owner's key
        return manager
    return make


@pytest.fixture
def manager(make_manager):
    return make_manager()


@pytest.fixture
def ready_order(manager, clock):
    """An order awaiting approval, and an active supplier."""

    store, approvals = manager.store, manager.approvals
    supplier = store.add_supplier("Test Supplier", "mock", "agent:test")
    request = store.request_supplier_status(supplier["id"], "active", "agent:test")
    approvals.approve(request["id"], manager.owner)
    store.set_supplier_status(supplier["id"], "active", request["id"], "agent:test")
    order, _ = store.add_order(
        "shopify", "1001", [{"sku": "MOP-1", "title": "Flat mop", "quantity": 2,
                             "unit_price_cents": 2499}], 4998, clock(), "agent:test")
    store.move_order(order["id"], "validated", "agent:test")
    store.move_order(order["id"], "awaiting_approval", "agent:test")
    return order["id"], supplier["id"]
