"""
The human approval gate.

SOVEN's agent permissions take approved=True from whoever calls, which is
fine for drafting but not for money. Here an approval is a stored request that

    - only the owner can approve: the decision is signed with a key locked by
      their passphrase, and SOVEN holds only the half that checks signatures,
    - covers one exact action: change the price, quantity or supplier
      afterwards and it no longer matches,
    - works once, and stops working after COMMERCE_APPROVAL_TTL_HOURS.

This does not protect against someone who controls the machine: they could
change this code, the public key in the settings, or read the passphrase as
it is typed. See "Limits" in docs/commerce/SECURITY.md.

The list of gated actions is code, not a setting, so nothing can switch the
gate off at run time.
"""

import hashlib
import json
import uuid
from datetime import timedelta

from soven.commerce.clock import stamp, utc_now
from soven.commerce.errors import ApprovalError, NotFound
from soven.commerce.keys import signed_by
from soven.commerce.money import check_cents, show
from soven.commerce.redaction import assert_clean

OWNER = "owner"

PUBLISH_PRODUCT = "publish_product"
CHANGE_PRICE = "change_price"
SPEND_MONEY = "spend_money"
PLACE_SUPPLIER_ORDER = "place_supplier_order"
ISSUE_REFUND = "issue_refund"
CHANGE_SUPPLIER = "change_supplier"
CHANGE_STOREFRONT = "change_storefront"

MONEY_ACTIONS = {SPEND_MONEY, PLACE_SUPPLIER_ORDER, ISSUE_REFUND}
GATED_ACTIONS = MONEY_ACTIONS | {PUBLISH_PRODUCT, CHANGE_PRICE, CHANGE_SUPPLIER,
                                 CHANGE_STOREFRONT}


class ApprovalService:

    def __init__(self, db, audit, config, control, clock=utc_now):
        self.control = control
        self.db, self.audit, self.config, self.clock = db, audit, config, clock

    # ---------- asking ----------

    def request(self, action: str, entity_type: str, entity_id, payload: dict, summary: str,
                requested_by: str, amount_cents: int | None = None) -> dict:
        """Ask the owner. Asking again for the same thing returns the open request."""

        self._check_action(action, amount_cents)
        if not summary.strip() or not requested_by.strip():
            raise ValueError("An approval request needs a summary and who is asking.")
        for text in (summary, requested_by, entity_type, str(entity_id)):
            # Control characters could hide or fake text on the owner's screen.
            if not text.isprintable():
                raise ValueError("An approval request can't contain control characters.")
        assert_clean({"payload": payload, "summary": summary}, "The approval request")
        mark = self._fingerprint(action, entity_type, entity_id, payload, amount_cents)
        self.expire_old()
        now = self.clock()
        with self.db.transaction() as c:
            row = c.execute("SELECT id FROM approval_requests WHERE fingerprint = ? "
                            "AND status IN ('pending','approved')", (mark,)).fetchone()
            if row:
                return self.get(row["id"])
            approval_id = uuid.uuid4().hex[:12]
            c.execute(
                "INSERT INTO approval_requests (id, action, entity_type, entity_id, summary, "
                "payload, fingerprint, amount_cents, currency, requested_by, requested_at, "
                "expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (approval_id, action, entity_type, str(entity_id), summary.strip(),
                 json.dumps(payload, sort_keys=True), mark, amount_cents, self.config.currency,
                 requested_by, stamp(now),
                 stamp(now + timedelta(hours=self.config.approval_ttl_hours))))
            self.audit.record(requested_by, "approval.request", "approval", approval_id,
                              gated_action=action, target=f"{entity_type}:{entity_id}",
                              amount_cents=amount_cents)
            return self.get(approval_id)

    # ---------- deciding (the owner) ----------

    def approve(self, approval_id: str, signer, note: str = "") -> dict:
        """signer is the unlocked owner key (keys.OwnerSigner)."""

        return self._decide(approval_id, "approved", signer, note)

    def reject(self, approval_id: str, signer, note: str = "") -> dict:
        return self._decide(approval_id, "rejected", signer, note)

    def _decide(self, approval_id, status, signer, note) -> dict:
        self.expire_old()
        request, decided_at = self.get(approval_id), stamp(self.clock())
        if not self.config.owner_public_key:
            self._deny("unknown", approval_id, "no owner key is set up (run setup-owner)")
        # What the owner was shown must be what gets signed.
        if request["fingerprint"] != self._fingerprint(
                request["action"], request["entity_type"], request["entity_id"],
                request["payload"], request["amount_cents"]):
            self._deny("unknown", approval_id, "the stored request was altered")
        message = self._statement(approval_id, status, request["fingerprint"],
                                  request["expires_at"], decided_at)
        signature = signer.sign(message) if hasattr(signer, "sign") else ""
        if not signed_by(self.config.owner_public_key, message, signature):
            self._deny("unknown", approval_id, "only the owner's key can decide approvals")
        with self.db.transaction() as c:
            request = self.get(approval_id)
            if request["status"] != "pending":
                raise ApprovalError(f"Request {approval_id} is already {request['status']}.")
            c.execute("UPDATE approval_requests SET status = ?, decided_by = ?, decided_at = ?, "
                      "note = ?, signature = ? WHERE id = ?",
                      (status, OWNER, decided_at, note, signature, approval_id))
            self.audit.record(OWNER, f"approval.{status}", "approval", approval_id,
                              gated_action=request["action"], note=note)
            return self.get(approval_id)

    # ---------- using ----------

    def consume(self, approval_id: str, action: str, entity_type: str, entity_id, payload: dict,
                used_by: str, amount_cents: int | None = None) -> dict:
        """Spend an approval on the action about to happen, or raise ApprovalError.

        Call it in the same transaction as the record of the action.
        """

        self._check_action(action, amount_cents)
        mark = self._fingerprint(action, entity_type, entity_id, payload, amount_cents)
        request = self.db.one("SELECT * FROM approval_requests WHERE id = ?", (approval_id,))
        now = stamp(self.clock())
        paused = self.control.paused()
        if paused:
            reason = f"commerce is paused ({paused})"
        elif request is None:
            reason = "no such approval"
        elif request["status"] != "approved":
            reason = f"the request is {request['status']}, not approved"
        elif request["expires_at"] <= now:
            reason = "the approval has expired"
        elif request["fingerprint"] != mark:
            reason = "the approval is for something different"
        elif not signed_by(self.config.owner_public_key,
                           self._statement(approval_id, "approved", mark, request["expires_at"],
                                           request["decided_at"]), request["signature"]):
            reason = "the approval doesn't carry the owner's signature"
        else:
            with self.db.transaction() as c:
                # Checked again in the update: two workers can't both spend it.
                changed = c.execute(
                    "UPDATE approval_requests SET status = 'used', used_at = ? "
                    "WHERE id = ? AND status = 'approved'", (now, approval_id)).rowcount
                if changed == 1:
                    self.audit.record(used_by, "approval.use", "approval", approval_id,
                                      gated_action=action, target=f"{entity_type}:{entity_id}",
                                      amount_cents=amount_cents)
                    return self.get(approval_id)
            reason = "the approval was just used"
        self._deny(used_by, approval_id, reason, gated_action=action,
                   target=f"{entity_type}:{entity_id}")

    # ---------- reading ----------

    def get(self, approval_id: str) -> dict:
        row = self.db.one("SELECT * FROM approval_requests WHERE id = ?", (approval_id,))
        if row is None:
            raise NotFound(f"No approval request {approval_id}.")
        row["payload"] = json.loads(row["payload"])
        return row

    def list(self, status: str = "pending") -> list[dict]:
        self.expire_old()
        ids = self.db.query("SELECT id FROM approval_requests WHERE status = ? "
                            "ORDER BY requested_at", (status,))
        return [self.get(row["id"]) for row in ids]

    def expire_old(self) -> int:
        with self.db.transaction() as c:
            old = c.execute("SELECT id FROM approval_requests WHERE status IN "
                            "('pending','approved') AND expires_at <= ?",
                            (stamp(self.clock()),)).fetchall()
            for row in old:
                c.execute("UPDATE approval_requests SET status = 'expired' WHERE id = ?",
                          (row["id"],))
                self.audit.record("system", "approval.expired", "approval", row["id"])
            return len(old)

    # ---------- helpers ----------

    def _check_action(self, action, amount_cents) -> None:
        if action not in GATED_ACTIONS:
            raise ValueError(f"Unknown gated action: {action}")
        if amount_cents is not None:
            check_cents(amount_cents)
        if action in MONEY_ACTIONS:
            if amount_cents is None:
                raise ValueError(f"{action} needs an amount.")
            if amount_cents > self.config.max_action_cents:
                raise ApprovalError(
                    f"{show(amount_cents)} is over the limit for one action "
                    f"({show(self.config.max_action_cents)}, COMMERCE_MAX_ACTION_USD).")

    def _fingerprint(self, action, entity_type, entity_id, payload, amount_cents) -> str:
        body = json.dumps([action, entity_type, str(entity_id), payload, amount_cents,
                           self.config.currency], sort_keys=True, allow_nan=False)
        return hashlib.sha256(body.encode("utf-8")).hexdigest()

    def _statement(self, approval_id, status, fingerprint, expires_at, decided_at) -> bytes:
        """What the owner signs. It names the mode, so an approval from a
        test database is worthless in another."""

        return json.dumps(["soven-commerce-approval-v1", self.config.mode, approval_id, status,
                           fingerprint, expires_at, decided_at]).encode("utf-8")

    def _deny(self, actor, approval_id, reason, **details):
        # Inside a caller's transaction this record is rolled back with
        # everything else; CommerceStore._gated writes it again afterwards.
        self.audit.record(actor, "approval.denied", "approval", approval_id, "denied",
                          reason=reason, **details)
        raise ApprovalError(f"Not allowed: {reason}.")
