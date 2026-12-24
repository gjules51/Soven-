"""
Background jobs stored in the database.

    - the same idempotency key is accepted once, ever: a repeated webhook
      (Shopify resends them) or schedule tick adds nothing
    - a failed job is retried after 1, 2, 4, 8... minutes, then marked "dead"
    - a job whose process died is picked up again when its lease runs out

A job can therefore run more than once. Handlers must be safe to repeat,
which is why supplier orders also have their own idempotency key (store.py).
"""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from soven.commerce.clock import stamp, utc_now
from soven.commerce.logs import commerce_logger
from soven.commerce.redaction import assert_clean, redact_text

LEASE = timedelta(minutes=10)
FIRST_RETRY = timedelta(minutes=1)
LONGEST_RETRY = timedelta(hours=6)


class PermanentError(Exception):
    """Raised by a handler when retrying can't help."""


@dataclass(frozen=True)
class Schedule:
    """Run a job every so often. One job per interval, however often we check."""

    kind: str
    every: timedelta

    def key(self, now: datetime) -> str:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        return f"schedule:{self.kind}:{(now - epoch) // self.every}"


class JobQueue:

    def __init__(self, db, audit, max_attempts: int = 5, clock=utc_now):
        self.db, self.audit = db, audit
        self.max_attempts, self.clock = max_attempts, clock
        self.log = commerce_logger("jobs")

    def enqueue(self, kind: str, idempotency_key: str, payload: dict | None = None,
                run_at: datetime | None = None) -> tuple[dict, bool]:
        """(job, True), or (the existing job, False) for a duplicate."""

        payload = payload or {}
        if not kind or not idempotency_key:
            raise ValueError("A job needs a kind and an idempotency key.")
        assert_clean({"payload": payload, "id": idempotency_key}, "The job")
        now = stamp(self.clock())
        with self.db.transaction() as c:
            created = c.execute(
                "INSERT INTO automation_jobs (kind, idempotency_key, payload, max_attempts, "
                "run_at, created_at, updated_at) VALUES (?,?,?,?,?,?,?) "
                "ON CONFLICT (idempotency_key) DO NOTHING",
                (kind, idempotency_key, json.dumps(payload, sort_keys=True), self.max_attempts,
                 stamp(run_at) if run_at else now, now, now)).rowcount == 1
            return self._load("idempotency_key = ?", idempotency_key), created

    def claim(self) -> dict | None:
        """Take the next due job. Safe with several workers."""

        now = self.clock()
        with self.db.transaction() as c:
            # Its last allowed attempt never came back: give up on it.
            for row in c.execute(
                    "SELECT id, kind FROM automation_jobs WHERE status = 'running' "
                    "AND lease_until <= ? AND attempts >= max_attempts", (stamp(now),)).fetchall():
                self._bury(c, row["id"], row["kind"], "the worker stopped without finishing")
            row = c.execute(
                "SELECT id FROM automation_jobs WHERE (status = 'queued' AND run_at <= ?) "
                "OR (status = 'running' AND lease_until <= ?) ORDER BY run_at, id LIMIT 1",
                (stamp(now), stamp(now))).fetchone()
            if row is None:
                return None
            c.execute("UPDATE automation_jobs SET status = 'running', attempts = attempts + 1, "
                      "lease_until = ?, updated_at = ? WHERE id = ?",
                      (stamp(now + LEASE), stamp(now), row["id"]))
            return self._load("id = ?", row["id"])

    def succeed(self, job: dict) -> bool:
        """False if the job was taken over by another worker meanwhile."""

        with self.db.transaction() as c:
            return self._finish(c, job, "succeeded", "", None)

    def fail(self, job: dict, error: Exception) -> None:
        text = redact_text(f"{type(error).__name__}: {error}")[:500]
        with self.db.transaction() as c:
            if isinstance(error, PermanentError) or job["attempts"] >= job["max_attempts"]:
                if self._owns(c, job):
                    self._bury(c, job["id"], job["kind"], text)
                return
            wait = min(FIRST_RETRY * 2 ** (job["attempts"] - 1), LONGEST_RETRY)
            self._finish(c, job, "queued", text, self.clock() + wait)
        self.log.warning("job %s (%s) failed, will retry: %s", job["id"], job["kind"], text)

    def counts(self) -> dict:
        found = {r["status"]: r["n"] for r in self.db.query(
            "SELECT status, COUNT(*) AS n FROM automation_jobs GROUP BY status")}
        return {s: found.get(s, 0) for s in ("queued", "running", "succeeded", "dead")}

    def dead(self) -> list[dict]:
        return self.db.query("SELECT id, kind, attempts, last_error, updated_at "
                             "FROM automation_jobs WHERE status = 'dead' ORDER BY id")

    # ---------- helpers ----------

    def _load(self, where: str, value) -> dict:
        job = self.db.one(f"SELECT * FROM automation_jobs WHERE {where}", (value,))
        job["payload"] = json.loads(job["payload"])
        return job

    @staticmethod
    def _owns(c, job) -> bool:
        # attempts grows on every claim, so it identifies this claim.
        return c.execute("SELECT 1 FROM automation_jobs WHERE id = ? AND status = 'running' "
                         "AND attempts = ?", (job["id"], job["attempts"])).fetchone() is not None

    def _finish(self, c, job, status, error, run_at) -> bool:
        return c.execute(
            "UPDATE automation_jobs SET status = ?, last_error = ?, lease_until = NULL, "
            "run_at = COALESCE(?, run_at), updated_at = ? "
            "WHERE id = ? AND status = 'running' AND attempts = ?",
            (status, error, stamp(run_at) if run_at else None, stamp(self.clock()),
             job["id"], job["attempts"])).rowcount == 1

    def _bury(self, c, job_id, kind, error) -> None:
        c.execute("UPDATE automation_jobs SET status = 'dead', last_error = ?, "
                  "lease_until = NULL, updated_at = ? WHERE id = ?",
                  (error, stamp(self.clock()), job_id))
        self.audit.record("system", "job.dead", "job", job_id, "failed", kind=kind, error=error)
        self.log.error("job %s (%s) gave up: %s", job_id, kind, error)
