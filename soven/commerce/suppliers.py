"""
Suppliers behind one interface, so the rest of commerce never knows (or
cares) which one it is talking to.

A real supplier becomes a class like MockSupplier once its documentation and
credentials exist. Each says what it can do in `capabilities`; anything else
raises NotSupported. Ordering and tracking are named here but no adapter offers
them: they arrive in Phase 4, behind the owner's approval.
"""

from abc import ABC
from dataclasses import dataclass
from datetime import timedelta

from soven.commerce import simulated
from soven.commerce.clock import parse
from soven.commerce.errors import CommerceError

CATALOG, STOCK, ORDER, TRACKING = "catalog", "stock", "order", "tracking"
REPEAT_AFTER = timedelta(hours=12)   # an unchanged price is noted again after this


class SupplierError(CommerceError):
    """The supplier could not answer. Trying again later may help."""


class NotSupported(CommerceError):
    """This supplier has no such feature."""


@dataclass(frozen=True)
class Quote:
    """What a supplier says about one product. None means it didn't say."""

    product_sku: str
    supplier_sku: str
    unit_cost_cents: int | None
    shipping_cents: int | None
    delivery_days: int | None
    stock: int | None


class SupplierAdapter(ABC):
    name = ""
    adapter_id = ""
    quality = "verified"        # how far its numbers can be trusted
    source = ""
    reliability = None          # 0-100 when known
    capabilities = frozenset()

    def quotes(self) -> list[Quote]:
        raise NotSupported(f"{self.name} has no product feed.")

    def submit_order(self, *args, **kwargs):
        raise NotSupported(f"{self.name} can't take orders through SOVEN.")

    def tracking(self, supplier_order_id: str):
        raise NotSupported(f"{self.name} has no tracking.")


class MockSupplier(SupplierAdapter):
    """Made-up suppliers for testing. Contacts nobody and can't take orders."""

    quality = "mock"
    source = simulated.SOURCE
    capabilities = frozenset({CATALOG, STOCK})

    def __init__(self, name: str, details: dict, failing: bool = False):
        self.name, self.adapter_id = name, "mock"
        self.reliability, self._quotes = details["reliability"], details["quotes"]
        self.failing = failing      # pretend to be down

    def quotes(self) -> list[Quote]:
        if self.failing:
            raise SupplierError(f"{self.name} did not answer.")
        return [Quote(sku, f"{self.name[-1]}-{sku}", *numbers)
                for sku, numbers in self._quotes.items()]


def mock_suppliers() -> list[MockSupplier]:
    return [MockSupplier(name, details) for name, details in simulated.SUPPLIERS.items()]


class SupplierDirectory:
    """The suppliers in use, and the copying of their prices and stock into
    commerce's records."""

    def __init__(self, store, research, clock, adapters=()):
        self.store, self.research, self.clock = store, research, clock
        self.adapters = list(adapters)

    def status(self) -> dict:
        kinds = {a.quality for a in self.adapters}
        if kinds <= {"mock"}:
            return {"connected": False,
                    "detail": f"{len(self.adapters)} simulated suppliers, no real ones"}
        return {"connected": True, "detail": ", ".join(a.name for a in self.adapters)}

    def sync(self, actor: str) -> dict:
        """Record every supplier's current prices and stock. One supplier
        failing doesn't stop the others."""

        products = {p["sku"]: p["id"] for p in self.store.products()}
        result = {"offers": 0, "unmatched": [], "failed": {}}
        for adapter in self.adapters:
            try:
                quotes = adapter.quotes()
            except CommerceError as error:
                result["failed"][adapter.name] = str(error)
                continue
            supplier = self._supplier(adapter, actor)
            if adapter.reliability is not None:
                self.research.note_signal("reliability", adapter.reliability, adapter.quality,
                                          adapter.source, supplier_id=supplier)
            for quote in quotes:
                product = products.get(quote.product_sku)
                if product is None:
                    result["unmatched"].append(quote.supplier_sku)
                elif self._record(adapter, supplier, product, quote, actor):
                    result["offers"] += 1
        return result

    def _supplier(self, adapter, actor) -> int:
        row = self.store.db.one("SELECT id FROM suppliers WHERE name = ?", (adapter.name,))
        return row["id"] if row else self.store.add_supplier(
            adapter.name, adapter.adapter_id, actor)["id"]

    def _record(self, adapter, supplier, product, quote, actor) -> bool:
        now = self.clock()
        last = self.store.db.one("SELECT * FROM supplier_offers WHERE product_id = ? AND "
                                 "supplier_id = ? ORDER BY id DESC LIMIT 1", (product, supplier))
        stock = self.store.stock(product, supplier)
        unchanged = last and stock and now - parse(last["created_at"]) < REPEAT_AFTER and (
            last["unit_cost_cents"], last["shipping_cents"], last["delivery_days"],
            stock["quantity"]) == (quote.unit_cost_cents, quote.shipping_cents,
                                   quote.delivery_days, quote.stock)
        if unchanged:
            return False
        with self.store.db.transaction():
            self.store.add_offer(product, supplier, quote.supplier_sku, adapter.quality,
                                 adapter.source, actor, quote.unit_cost_cents,
                                 quote.shipping_cents, now, quote.delivery_days)
            self.store.record_stock(product, quote.stock, adapter.quality, adapter.source, supplier)
        return True
