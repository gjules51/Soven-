"""
Commerce records: products, suppliers, offers, orders, fulfillments, stock
and money. Every change is audited in the same transaction.

Customer names, emails and addresses are deliberately not stored: Shopify
keeps them, and they are fetched only at the moment they are needed.
"""

import json
from contextlib import contextmanager
from datetime import datetime

from soven.commerce import approvals as gate
from soven.commerce import states
from soven.commerce.clock import stamp, utc_now
from soven.commerce.errors import ApprovalError, CommerceError, InvalidTransition, NotFound
from soven.commerce.money import check_cents

# What each kind of transaction does to cash.
INCOME = {"sale"}
EXPENSES = {"product_cost", "shipping_cost", "platform_fee", "payment_fee", "advertising",
            "refund", "return_cost", "other_expense"}
QUALITIES = {"verified", "estimate", "mock"}
SUPPLIER_STATUSES = {"candidate", "active", "suspended"}


def _text(value, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} can't be empty.")
    return value.strip()


class CommerceStore:

    def __init__(self, db, audit, approvals, config, clock=utc_now):
        self.db, self.audit, self.approvals = db, audit, approvals
        self.config, self.clock = config, clock

    # ---------- products (drafts; publishing arrives with Shopify in Phase 3) ----------

    def add_product(self, sku: str, title: str, actor: str, category: str = "",
                    description: str = "", price_cents: int | None = None,
                    facts: dict | None = None, facts_quality: str = "estimate") -> dict:
        """facts: what the product is (contents, size, material...). Listings
        are written only from these."""

        self.check_quality(facts_quality)
        if price_cents is not None:
            check_cents(price_cents, "price")
        now = self._now()
        with self.db.transaction() as c:
            new = c.execute(
                "INSERT INTO products (sku, title, category, description, price_cents, currency, "
                "created_at, updated_at, facts, facts_quality) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (_text(sku, "SKU"), _text(title, "Title"), category, description, price_cents,
                 self.config.currency, now, now, json.dumps(facts or {}, sort_keys=True),
                 facts_quality)).lastrowid
            self.audit.record(actor, "product.create", "product", new, sku=sku,
                              price_cents=price_cents)
            return self.product(new)

    def product(self, product_id: int) -> dict:
        return self._get("products", product_id)

    def products(self, status: str | None = None) -> list[dict]:
        if status is None:
            return self.db.query("SELECT * FROM products ORDER BY id")
        return self.db.query("SELECT * FROM products WHERE status = ? ORDER BY id", (status,))

    # ---------- suppliers ----------

    def add_supplier(self, name: str, adapter: str, actor: str, website: str = "",
                     notes: str = "") -> dict:
        """New suppliers are candidates: no order can go to one until it is activated."""

        now = self._now()
        with self.db.transaction() as c:
            new = c.execute(
                "INSERT INTO suppliers (name, adapter, website, notes, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?)",
                (_text(name, "Name"), _text(adapter, "Adapter"), website, notes, now, now)).lastrowid
            self.audit.record(actor, "supplier.create", "supplier", new, name=name, adapter=adapter)
            return self.supplier(new)

    def supplier(self, supplier_id: int) -> dict:
        return self._get("suppliers", supplier_id)

    def request_supplier_status(self, supplier_id: int, status: str, requested_by: str) -> dict:
        supplier = self.supplier(supplier_id)
        return self.approvals.request(
            summary=f"Change supplier {supplier['name']} from {supplier['status']} to {status}",
            requested_by=requested_by, **self._supplier_action(supplier, status))

    def set_supplier_status(self, supplier_id: int, status: str, approval_id: str,
                            actor: str) -> dict:
        action = self._supplier_action(self.supplier(supplier_id), status)
        with self._gated(actor, approval_id, action) as c:
            c.execute("UPDATE suppliers SET status = ?, updated_at = ? WHERE id = ?",
                      (status, self._now(), supplier_id))
            self.audit.record(actor, "supplier.status", "supplier", supplier_id,
                              old=action["payload"]["from"], new=status)
            return self.supplier(supplier_id)

    @staticmethod
    def _supplier_action(supplier: dict, status: str) -> dict:
        if status not in SUPPLIER_STATUSES:
            raise ValueError(f"Unknown supplier status: {status}")
        return {"action": gate.CHANGE_SUPPLIER, "entity_type": "supplier",
                "entity_id": supplier["id"],
                "payload": {"from": supplier["status"], "to": status}}

    # ---------- supplier offers and stock (each number says where it came from) ----------

    def add_offer(self, product_id: int, supplier_id: int, supplier_sku: str, quality: str,
                  source: str, actor: str, unit_cost_cents: int | None = None,
                  shipping_cents: int | None = None, checked_at: datetime | None = None,
                  delivery_days: int | None = None) -> dict:
        """Record a supplier's price as seen now. Unknown costs stay None, never 0."""

        self.check_quality(quality)
        if quality == "verified" and checked_at is None:
            raise ValueError("A verified offer needs the time it was checked.")
        for value, field in ((unit_cost_cents, "unit cost"), (shipping_cents, "shipping")):
            if value is not None:
                check_cents(value, field)
        with self.db.transaction() as c:
            new = c.execute(
                "INSERT INTO supplier_offers (product_id, supplier_id, supplier_sku, "
                "unit_cost_cents, shipping_cents, currency, quality, source, checked_at, "
                "created_at, delivery_days) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (product_id, supplier_id, _text(supplier_sku, "Supplier SKU"), unit_cost_cents,
                 shipping_cents, self.config.currency, quality, _text(source, "Source"),
                 stamp(checked_at) if checked_at else None, self._now(),
                 delivery_days)).lastrowid
            self.audit.record(actor, "offer.record", "product", product_id, offer_id=new,
                              supplier_id=supplier_id, quality=quality)
            return self._get("supplier_offers", new)

    def offers(self, product_id: int) -> list[dict]:
        """Newest first."""

        return self.db.query("SELECT * FROM supplier_offers WHERE product_id = ? "
                             "ORDER BY id DESC", (product_id,))

    def record_stock(self, product_id: int, quantity: int | None, quality: str, source: str,
                     supplier_id: int | None = None) -> dict:
        """quantity None means the source didn't say, which is not the same as 0."""

        self.check_quality(quality)
        if quantity is not None and (type(quantity) is not int or quantity < 0):
            raise ValueError("quantity must be a whole number, 0 or more.")
        with self.db.transaction() as c:
            new = c.execute(
                "INSERT INTO inventory_snapshots (product_id, supplier_id, quantity, quality, "
                "source, taken_at) VALUES (?,?,?,?,?,?)",
                (product_id, supplier_id, quantity, quality, _text(source, "Source"),
                 self._now())).lastrowid
            return self._get("inventory_snapshots", new)

    def stock(self, product_id: int, supplier_id: int | None = None) -> dict | None:
        """The latest stock figure, or None if there is none."""

        return self.db.one("SELECT * FROM inventory_snapshots WHERE product_id = ? "
                           "AND supplier_id IS ? ORDER BY id DESC LIMIT 1",
                           (product_id, supplier_id))

    # ---------- orders ----------

    def add_order(self, channel: str, external_id: str, items: list[dict], total_cents: int,
                  placed_at: datetime, actor: str, number: str = "",
                  ship_country: str = "") -> tuple[dict, bool]:
        """(order, True), or (the order we already have, False) for a repeat."""

        channel, external_id = _text(channel, "Channel"), _text(str(external_id), "Order id")
        if not items:
            raise ValueError("An order needs at least one item.")
        check_cents(total_cents, "total")
        now = self._now()
        with self.db.transaction() as c:
            existing = c.execute("SELECT id FROM orders WHERE channel = ? AND external_id = ?",
                                 (channel, external_id)).fetchone()
            if existing:
                return self.order(existing["id"]), False
            new = c.execute(
                "INSERT INTO orders (channel, external_id, number, status, total_cents, currency, "
                "ship_country, placed_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (channel, external_id, number, states.RECEIVED, total_cents,
                 self.config.currency, ship_country, stamp(placed_at), now, now)).lastrowid
            for item in items:
                c.execute(
                    "INSERT INTO order_items (order_id, product_id, sku, title, quantity, "
                    "unit_price_cents) VALUES (?,?,?,?,?,?)",
                    (new, item.get("product_id"), _text(item["sku"], "SKU"),
                     _text(item["title"], "Title"), item["quantity"],
                     check_cents(item["unit_price_cents"], "unit price")))
            self.audit.record(actor, "order.create", "order", new, channel=channel,
                              external_id=external_id, total_cents=total_cents)
            return self.order(new), True

    def order(self, order_id: int) -> dict:
        order = self._get("orders", order_id)
        order["items"] = self.db.query("SELECT * FROM order_items WHERE order_id = ? ORDER BY id",
                                       (order_id,))
        return order

    def move_order(self, order_id: int, target: str, actor: str, reason: str = "") -> dict:
        with self.db.transaction() as c:
            order = self.order(order_id)
            states.check_transition(order["status"], target, order["resume_status"])
            attention = target == states.NEEDS_ATTENTION
            if attention:
                _text(reason, "The reason an order needs attention")
            if target == states.SUBMITTED and not c.execute(
                    "SELECT 1 FROM fulfillments WHERE order_id = ?", (order_id,)).fetchone():
                raise InvalidTransition("An order is only submitted once it has an approved "
                                        "fulfillment.")
            c.execute("UPDATE orders SET status = ?, resume_status = ?, attention_reason = ?, "
                      "updated_at = ? WHERE id = ?",
                      (target, order["status"] if attention else None,
                       reason if attention else "", self._now(), order_id))
            self.audit.record(actor, "order.status", "order", order_id, old=order["status"],
                              new=target, reason=reason)
            return self.order(order_id)

    # ---------- fulfillments (the only way to a supplier order) ----------

    def request_fulfillment(self, order_id: int, supplier_id: int, cost_cents: int,
                            requested_by: str) -> dict:
        """Ask the owner to approve buying this order from this supplier at this cost."""

        order, supplier = self.order(order_id), self.supplier(supplier_id)
        return self.approvals.request(
            summary=f"Order {order['number'] or order['external_id']} from {supplier['name']}: "
                    + ", ".join(f"{i['quantity']} x {i['sku']}" for i in order["items"]),
            requested_by=requested_by, **self._fulfillment_action(order, supplier, cost_cents))

    def create_fulfillment(self, order_id: int, supplier_id: int, cost_cents: int,
                           approval_id: str, actor: str) -> tuple[dict, bool]:
        """(fulfillment, True), or (the existing one, False) for a repeat.

        This records the approved intent; it contacts nobody. Phase 4 submits
        it to the supplier using its idempotency_key.
        """

        existing = self._fulfillment(order_id, supplier_id)
        if existing:
            if existing["cost_cents"] != cost_cents:
                raise CommerceError(f"Order {order_id} already has a fulfillment from this "
                                    "supplier at a different cost.")
            return existing, False
        order, supplier = self.order(order_id), self.supplier(supplier_id)
        if supplier["status"] != "active":
            raise CommerceError(f"Supplier {supplier['name']} is {supplier['status']}, not active.")
        if order["status"] != states.AWAITING_APPROVAL:
            raise InvalidTransition(f"The order is {order['status']}, not awaiting approval.")
        action = self._fulfillment_action(order, supplier, cost_cents)
        now = self._now()
        with self._gated(actor, approval_id, action) as c:
            if self.order(order_id) != order or self.supplier(supplier_id) != supplier:
                raise CommerceError("The order or supplier just changed; check it again.")
            new = c.execute(
                "INSERT INTO fulfillments (order_id, supplier_id, approval_id, idempotency_key, "
                "cost_cents, currency, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (order_id, supplier_id, approval_id,
                 # The shop's own order id: local ids can repeat after a restore.
                 f"{order['channel']}-{order['external_id']}-{supplier_id}",
                 cost_cents, self.config.currency, now, now)).lastrowid
            self.audit.record(actor, "fulfillment.create", "order", order_id, fulfillment_id=new,
                              supplier_id=supplier_id, cost_cents=cost_cents)
            return self._get("fulfillments", new), True

    def _fulfillment(self, order_id, supplier_id):
        return self.db.one("SELECT * FROM fulfillments WHERE order_id = ? AND supplier_id = ?",
                           (order_id, supplier_id))

    @staticmethod
    def _fulfillment_action(order, supplier, cost_cents) -> dict:
        return {"action": gate.PLACE_SUPPLIER_ORDER, "entity_type": "order",
                "entity_id": order["id"], "amount_cents": check_cents(cost_cents, "cost"),
                "payload": {"order": f"{order['channel']}:{order['external_id']}",
                            "supplier_id": supplier["id"], "supplier": supplier["name"],
                            "adapter": supplier["adapter"],
                            "items": [[i["sku"], i["quantity"]] for i in order["items"]]}}

    # ---------- money ----------

    def record_money(self, kind: str, amount_cents: int, source: str, external_ref: str,
                     quality: str, occurred_at: datetime, actor: str,
                     order_id: int | None = None) -> tuple[dict, bool]:
        """Add to the ledger. The same source + reference + kind counts once."""

        if kind not in INCOME | EXPENSES:
            raise ValueError(f"Unknown kind of transaction: {kind}")
        self.check_quality(quality)
        check_cents(amount_cents)
        source, external_ref = _text(source, "Source"), _text(external_ref, "Reference")
        with self.db.transaction() as c:
            created = c.execute(
                "INSERT INTO financial_transactions (kind, amount_cents, currency, order_id, "
                "source, external_ref, quality, occurred_at, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT (source, external_ref, kind) DO NOTHING",
                (kind, amount_cents, self.config.currency, order_id, source, external_ref,
                 quality, stamp(occurred_at), self._now())).rowcount == 1
            row = self.db.one("SELECT * FROM financial_transactions WHERE source = ? "
                              "AND external_ref = ? AND kind = ?", (source, external_ref, kind))
            if created:
                self.audit.record(actor, "money.record", "transaction", row["id"], kind=kind,
                                  amount_cents=amount_cents, quality=quality)
            elif row["amount_cents"] != amount_cents:
                raise CommerceError(f"{kind} {external_ref} from {source} is already recorded "
                                    "with a different amount.")
            return row, created

    # ---------- helpers ----------

    def counts(self) -> dict:
        return {t: self.db.one(f"SELECT COUNT(*) AS n FROM {t}")["n"]
                for t in ("products", "suppliers", "supplier_offers", "content_drafts", "orders",
                          "fulfillments", "financial_transactions")}

    def orders_needing_attention(self) -> list[dict]:
        return self.db.query("SELECT id, number, external_id, attention_reason FROM orders "
                             "WHERE status = 'needs_attention' ORDER BY id")

    def _get(self, table: str, record_id: int) -> dict:
        row = self.db.one(f"SELECT * FROM {table} WHERE id = ?", (record_id,))
        if row is None:
            raise NotFound(f"No record {record_id} in {table}.")
        return row

    def _now(self) -> str:
        return stamp(self.clock())

    def check_quality(self, quality: str) -> None:
        if quality not in QUALITIES:
            raise ValueError(f"quality must be one of {sorted(QUALITIES)}.")
        if quality == "mock" and self.config.mode != "mock":
            raise ValueError("Mock data can only be stored in mock mode.")

    @contextmanager
    def _gated(self, actor: str, approval_id: str, action: dict):
        """A transaction that starts by spending an approval. If anything in
        it fails the approval is given back; a refusal is still audited."""

        if self.db.in_transaction:
            raise CommerceError("Gated actions can't run inside another transaction.")
        try:
            with self.db.transaction() as c:
                self.approvals.consume(approval_id, used_by=actor, **action)
                yield c
        except ApprovalError as error:
            # The refusal consume() wrote was rolled back with the transaction.
            self.audit.record(actor, "approval.denied", "approval", approval_id, "denied",
                              reason=str(error), gated_action=action["action"],
                              target=f"{action['entity_type']}:{action['entity_id']}")
            raise
