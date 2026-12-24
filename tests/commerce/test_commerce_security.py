"""Attempts to get around the owner, and the kill switch, key files and
database rules that stop them."""

import sqlite3
import stat
import subprocess
from pathlib import Path

import pytest

from soven.commerce import approvals as gate
from soven.commerce.config import PROJECT_ROOT
from soven.commerce.database import CommerceDatabase
from soven.commerce.errors import ApprovalError, CommerceError
from soven.commerce.keys import OwnerSigner, create_owner_key, unlock_owner_key
from soven.commerce.redaction import redact_text
from soven.commerce.schema import MIGRATIONS

PRICE = dict(action=gate.CHANGE_PRICE, entity_type="product", entity_id=1, payload={"to": 2499})


def ask(manager, **changes):
    return manager.approvals.request(
        **{**PRICE, "summary": "Raise the price", "requested_by": "agent:x", **changes})["id"]


def use(manager, request):
    return manager.approvals.consume(request, used_by="agent:x", **PRICE)


def sql(manager, statement, *args):
    with manager.db.transaction() as c:
        c.execute(statement, args)


# ---------- forging an approval ----------

def test_another_key_is_refused(manager):
    request = ask(manager)
    with pytest.raises(ApprovalError):
        manager.approvals.approve(request, OwnerSigner.generate())
    assert manager.approvals.get(request)["status"] == "pending"
    assert manager.audit.history(1)[0]["outcome"] == "denied"


def test_without_an_owner_key_nothing_can_be_approved(make_manager):
    manager = make_manager(owner_public_key="")
    with pytest.raises(ApprovalError):
        manager.approvals.approve(ask(manager), manager.owner)
    assert "setup-owner" in " ".join(manager.status()["attention"])


def test_an_approval_written_into_the_database_is_refused(manager):
    request = ask(manager)
    sql(manager, "UPDATE approval_requests SET status='approved', decided_by='owner', "
                 "decided_at='2027-01-04T12:00:00.000000Z', signature='AAAA' WHERE id=?", request)
    with pytest.raises(ApprovalError, match="signature"):
        use(manager, request)


def test_a_signature_cannot_be_moved_to_another_request(manager):
    good, bad = ask(manager), ask(manager, payload={"to": 1})
    row = manager.approvals.approve(good, manager.owner)
    sql(manager, "UPDATE approval_requests SET status='approved', decided_by='owner', "
                 "decided_at=?, signature=? WHERE id=?", row["decided_at"], row["signature"], bad)
    with pytest.raises(ApprovalError, match="signature"):
        manager.approvals.consume(bad, used_by="agent:x", **{**PRICE, "payload": {"to": 1}})


@pytest.mark.parametrize("change", [
    "status = 'approved'", "expires_at = '2099-01-01T00:00:00.000000Z'", "payload = '{}'",
    "signature = 'x'"])
def test_a_spent_approval_cannot_be_revived_or_edited(manager, change):
    request = ask(manager)
    manager.approvals.approve(request, manager.owner)
    use(manager, request)
    with pytest.raises(sqlite3.IntegrityError):
        sql(manager, f"UPDATE approval_requests SET {change} WHERE id = ?", request)


def test_what_was_shown_is_what_is_signed(manager):
    request = ask(manager)
    sql(manager, "DROP TRIGGER approval_request_fixed")
    sql(manager, "UPDATE approval_requests SET payload = '{\"to\": 1}' WHERE id = ?", request)
    with pytest.raises(ApprovalError, match="altered"):
        manager.approvals.approve(request, manager.owner)


@pytest.mark.parametrize("trick", ["ok\x1b[2K\x1b[1A", "ok\nid approved", "price \u202e99"])
def test_requests_cannot_hide_text_on_the_owners_screen(manager, trick):
    with pytest.raises(ValueError):
        ask(manager, summary=trick)


def test_a_fulfillment_cannot_be_inserted_around_the_gate(manager, ready_order):
    order, supplier = ready_order
    request = manager.store.request_fulfillment(order, supplier, 1500, "agent:x")["id"]
    insert = ("INSERT INTO fulfillments (order_id, supplier_id, approval_id, idempotency_key, "
              "cost_cents, currency, created_at, updated_at) VALUES (?,?,?,'k',1500,'USD','','')")
    with pytest.raises(sqlite3.IntegrityError):
        sql(manager, insert, order, supplier, request)
    manager.approvals.approve(request, manager.owner)
    made, _ = manager.store.create_fulfillment(order, supplier, 1500, request, "agent:x")
    assert made["idempotency_key"] == f"shopify-1001-{supplier}"
    with pytest.raises(sqlite3.IntegrityError):
        sql(manager, "UPDATE fulfillments SET cost_cents = 9 WHERE id = ?", made["id"])


def test_old_unsigned_approvals_end_with_the_upgrade(tmp_path, monkeypatch):
    monkeypatch.setattr("soven.commerce.database.MIGRATIONS", MIGRATIONS[:1])
    db = CommerceDatabase(tmp_path / "old.db", "mock")
    with db.transaction() as c:
        c.execute("INSERT INTO approval_requests (id, action, entity_type, entity_id, summary, "
                  "payload, fingerprint, currency, status, requested_by, requested_at, expires_at) "
                  "VALUES ('a','x','x','1','s','{}','f','USD','approved','x','','9')")
    monkeypatch.undo()
    db = CommerceDatabase(tmp_path / "old.db", "mock")
    assert db.one("SELECT status FROM approval_requests")["status"] == "expired"


# ---------- kill switch ----------

def test_pause_reaches_a_running_process(make_manager):
    running, other = make_manager(), make_manager()
    running.schedules.clear()
    ran = []

    def handler(manager, job):
        ran.append(1)
        other.control.pause("agent:x", "something looks wrong")

    running.register_job("x", handler)
    running.jobs.enqueue("x", "1")
    running.jobs.enqueue("x", "2")
    assert running.run_due()["paused"] and ran == [1]
    request = ask(running)
    running.approvals.approve(request, running.owner)
    with pytest.raises(ApprovalError, match="paused"):
        use(running, request)


def test_only_the_owner_resumes(manager):
    manager.control.pause("agent:x", "test")
    for signer in ("owner", OwnerSigner.generate()):
        with pytest.raises(ApprovalError):
            manager.control.resume(signer)
    manager.control.resume(manager.owner)
    assert manager.control.paused() == ""


def test_the_setting_cannot_be_lifted_from_inside(make_manager):
    manager = make_manager(paused=True)
    with pytest.raises(CommerceError):
        manager.control.resume(manager.owner)


# ---------- key files and permissions ----------

def test_owner_key_file(tmp_path):
    path = tmp_path / "keys" / "owner.age"
    public = create_owner_key(path, "a long passphrase")
    assert unlock_owner_key(path, "a long passphrase").public_key == public
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with pytest.raises(CommerceError, match="Wrong passphrase"):
        unlock_owner_key(path, "a wrong passphrase")
    with pytest.raises(CommerceError, match="already exists"):
        create_owner_key(path, "a long passphrase")
    with pytest.raises(CommerceError, match="at least"):
        create_owner_key(tmp_path / "x.age", "short")
    with pytest.raises(CommerceError, match="repository"):
        create_owner_key(PROJECT_ROOT / "data" / "x.age", "a long passphrase")


def test_the_database_is_private(tmp_path):
    path = tmp_path / "shop" / "c.db"
    path.parent.mkdir()
    path.touch(0o644)
    CommerceDatabase(path, "mock")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_other_soven_credentials_are_redacted(monkeypatch):
    monkeypatch.setenv("BUFFER_API_KEY", "unmarked-credential-value")
    assert "unmarked" not in redact_text("sent unmarked-credential-value")
    assert "AGE-SECRET" not in redact_text("AGE-SECRET-KEY-1" + "Q" * 58)


# ---------- the public repository ----------

def test_git_ignores_secret_files():
    names = [".env", "prod.env", ".envrc", "owner.key.age", "shop.db", "shop.sqlite", "x.pem",
             "refresh-token.txt", "tiktok_refresh_token.txt", "sign-in-link.txt",
             "data/commerce/mock.db"]
    found = subprocess.run(["git", "check-ignore", *names], cwd=PROJECT_ROOT,
                           capture_output=True, text=True).stdout.split()
    assert set(found) == set(names)


def test_no_tracked_file_holds_a_real_looking_key():
    import re
    # Split so this file doesn't match itself.
    pattern = re.compile(rb"sk-" rb"ant-[\w-]{20,}|AIza" rb"[\w-]{35}|GOCSPX" rb"-[\w-]{20,}|"
                         rb"\b1//0" rb"[\w-]{30,}|\bgh[pousr]" rb"_\w{30,}|github_pat" rb"_\w{30,}|"
                         rb"\bshp[a-z]{2,3}" rb"_[a-fA-F0-9]{32}|AGE-SECRET" rb"-KEY-1[A-Z0-9]{50,}")
    files = subprocess.run(["git", "ls-files", "-z"], cwd=PROJECT_ROOT, capture_output=True,
                           text=True, check=True).stdout.split("\0")
    media = {".ogg", ".otf", ".png", ".jpg", ".mp4"}
    bad = [f for f in files if f and Path(f).suffix not in media and (PROJECT_ROOT / f).is_file()
           and pattern.search((PROJECT_ROOT / f).read_bytes())]
    assert bad == []         # names only: never print the match
