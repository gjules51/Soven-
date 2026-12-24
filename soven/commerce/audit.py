"""
The audit trail: who did what, to which record, and how it ended.

Rows can't be changed or deleted, and each carries a hash of the one before,
so verify() notices editing, reordering and gaps. It can't notice the newest
rows being cut off by someone with write access to the file; keep backups.
"""

import hashlib
import json

from soven.commerce.clock import stamp, utc_now
from soven.commerce.redaction import redact

GENESIS = "0" * 64
_FIELDS = ("at", "actor", "action", "entity_type", "entity_id", "outcome", "details")


def _hash(prev: str, row: dict) -> str:
    body = json.dumps([prev] + [row[f] for f in _FIELDS], ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


class AuditTrail:

    def __init__(self, db, clock=utc_now):
        self.db, self.clock = db, clock

    def record(self, actor: str, action: str, entity_type: str, entity_id,
               outcome: str = "ok", **details) -> None:
        with self.db.transaction() as c:
            last = c.execute("SELECT hash FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
            prev = last["hash"] if last else GENESIS
            row = {"at": stamp(self.clock()), "actor": actor, "action": action,
                   "entity_type": entity_type, "entity_id": str(entity_id), "outcome": outcome,
                   "details": json.dumps(redact(details), sort_keys=True, ensure_ascii=False)}
            c.execute(
                "INSERT INTO audit_log (at, actor, action, entity_type, entity_id, outcome, "
                "details, prev_hash, hash) VALUES (?,?,?,?,?,?,?,?,?)",
                [row[f] for f in _FIELDS] + [prev, _hash(prev, row)])

    def history(self, limit: int = 50, entity_type: str | None = None, entity_id=None) -> list[dict]:
        """Newest first."""

        where, args = [], []
        if entity_type is not None:
            where.append("entity_type = ?")
            args.append(entity_type)
        if entity_id is not None:
            where.append("entity_id = ?")
            args.append(str(entity_id))
        rows = self.db.query(
            "SELECT * FROM audit_log" + (" WHERE " + " AND ".join(where) if where else "")
            + " ORDER BY seq DESC LIMIT ?", (*args, limit))
        for row in rows:
            row["details"] = json.loads(row["details"])
        return rows

    def verify(self) -> list[str]:
        """Problems found; empty means the chain is intact."""

        prev, expected = GENESIS, 1
        for row in self.db.query("SELECT * FROM audit_log ORDER BY seq"):
            if row["seq"] != expected:
                return [f"record {expected} is missing"]
            if row["prev_hash"] != prev or row["hash"] != _hash(prev, row):
                return [f"record {row['seq']} was altered"]
            prev, expected = row["hash"], expected + 1
        return []
