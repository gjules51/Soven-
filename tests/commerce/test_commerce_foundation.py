"""Configuration, money, redaction, database and audit trail."""

import json
import logging
import sqlite3
from decimal import Decimal

import pytest

from soven.commerce import schema
from soven.commerce.config import PROJECT_ROOT, load_config
from soven.commerce.database import CommerceDatabase
from soven.commerce.errors import CommerceError, ConfigError, SensitiveData
from soven.commerce.logs import RedactingFilter, commerce_logger
from soven.commerce.money import show, to_cents
from soven.commerce.redaction import MASK, assert_clean, redact, redact_text


# ---------- configuration ----------

def test_safe_defaults():
    config = load_config({})
    assert (config.mode, config.paused, config.max_action_cents) == ("mock", False, 10_000)
    assert config.database_path == PROJECT_ROOT / "data" / "commerce" / "mock.db"
    assert not config.shopify_credentials_present


@pytest.mark.parametrize("env", [
    {"COMMERCE_MODE": "live"},
    {"COMMERCE_MODE": "prod"},
    {"COMMERCE_PAUSED": "maybe"},
    {"COMMERCE_MAX_ACTION_USD": "lots"},
    {"COMMERCE_MAX_ACTION_USD": "-5"},
    {"COMMERCE_MAX_ACTION_USD": "NaN"},
    {"COMMERCE_APPROVAL_TTL_HOURS": "0"},
    {"COMMERCE_JOB_MAX_ATTEMPTS": "2.5"},
    {"SHOPIFY_STORE_DOMAIN": "greyeverstead.com"},
    {"COMMERCE_DB_PATH": "stats/commerce.db"},          # would be committed to git
    {"COMMERCE_DB_PATH": "data/../stats/commerce.db"},
    {"COMMERCE_OWNER_PUBLIC_KEY": "not-a-key"},
    {"COMMERCE_BACKUP_PUBLIC_KEY": "not-a-key", "COMMERCE_BACKUP_DIR": "/tmp"},
    {"COMMERCE_BACKUP_DIR": "/tmp"},                     # a folder but no key
])
def test_bad_settings_stop_startup(env):
    with pytest.raises(ConfigError):
        load_config(env)


def test_config_never_holds_credential_values():
    config = load_config({"SHOPIFY_CLIENT_ID": "id-value-123", "SHOPIFY_CLIENT_SECRET": "sec-value-123"})
    assert config.shopify_credentials_present
    assert "value-123" not in repr(config)


# ---------- money ----------

def test_money_is_exact():
    assert to_cents("19.99") == 1999
    assert to_cents(Decimal("0.10")) + to_cents("0.20") == to_cents("0.30")
    assert show(-123456) == "-1,234.56 USD"


@pytest.mark.parametrize("bad", [19.99, True, None])
def test_money_refuses_floats(bad):
    with pytest.raises(TypeError):
        to_cents(bad)


def test_money_refuses_fractions_of_a_cent():
    with pytest.raises(ValueError):
        to_cents("1.005")


# ---------- redaction ----------

FAKE_TOKEN = "shpat_" + "0123456789abcdef" * 2


@pytest.mark.parametrize("text", [
    f"failed with {FAKE_TOKEN}",
    f"X-Shopify-Access-Token: {FAKE_TOKEN}",
    'body {"client_secret": "abc123def456"}',
    "Authorization: Basic YWJjMTIzZGVmNDU2",
    "https://user:abc123def456@example.com/x",
    "ship to jane.doe@example.com",
])
def test_secrets_and_emails_leave_text(text):
    clean = redact_text(text)
    assert MASK in clean
    for secret in (FAKE_TOKEN, "abc123def456", "YWJj", "jane.doe"):
        assert secret not in clean


def test_configured_secret_values_are_removed(monkeypatch):
    monkeypatch.setenv("SHOPIFY_CLIENT_SECRET", "plain-looking-value")
    assert "plain-looking" not in redact_text("got plain-looking-value back")


def test_redact_nested_data():
    out = redact({"order": 5, "customer": {"email": "a@b.co", "phone": "555"}, "x": ["ok"]})
    assert out == {"order": 5, "customer": {"email": MASK, "phone": MASK}, "x": ["ok"]}


def test_assert_clean():
    assert_clean({"sku": "MOP-1", "items": (1, 2)}, "Test")
    with pytest.raises(SensitiveData):
        assert_clean({"shipping_address": "1 Main St"}, "Test")


def test_logs_are_redacted_including_tracebacks():
    logger = commerce_logger("test")
    assert any(isinstance(f, RedactingFilter) for f in logger.filters)
    lines = []

    class Catch(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    handler = Catch()
    logger.addHandler(handler)
    try:
        try:
            raise RuntimeError(f"bad token {FAKE_TOKEN}")
        except RuntimeError:
            logger.exception("call with %s failed", FAKE_TOKEN)
    finally:
        logger.removeHandler(handler)
    assert "RuntimeError" in lines[0] and FAKE_TOKEN not in lines[0]


# ---------- database ----------

def test_every_required_table_exists(manager):
    tables = {r["name"] for r in manager.db.query("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"products", "suppliers", "supplier_offers", "orders", "order_items", "fulfillments",
            "inventory_snapshots", "financial_transactions", "automation_jobs",
            "approval_requests", "audit_log"} <= tables


def test_records_survive_a_restart(make_manager):
    make_manager().store.add_product("A", "Thing", "owner")
    again = make_manager()
    assert [p["sku"] for p in again.store.products()] == ["A"]
    assert again.db.version == len(schema.MIGRATIONS)


def test_a_failed_migration_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "m.db"
    CommerceDatabase(path, "mock")
    monkeypatch.setattr("soven.commerce.database.MIGRATIONS",
                        schema.MIGRATIONS + ["CREATE TABLE extra (id INTEGER);\nBROKEN;"])
    with pytest.raises(sqlite3.Error):
        CommerceDatabase(path, "mock")
    monkeypatch.undo()
    db = CommerceDatabase(path, "mock")
    assert db.version == len(schema.MIGRATIONS)
    assert db.one("SELECT 1 FROM sqlite_master WHERE name = 'extra'") is None


def test_newer_database_is_refused(tmp_path):
    db = CommerceDatabase(tmp_path / "n.db", "mock")
    with db.transaction() as c:
        c.execute("PRAGMA user_version = 99")
    with pytest.raises(CommerceError):
        CommerceDatabase(tmp_path / "n.db", "mock")


def test_mock_and_sandbox_data_never_mix(tmp_path):
    CommerceDatabase(tmp_path / "x.db", "mock")
    with pytest.raises(ConfigError):
        CommerceDatabase(tmp_path / "x.db", "sandbox")


def test_nested_transactions_roll_back_together(manager):
    with pytest.raises(RuntimeError):
        with manager.db.transaction():
            manager.store.add_product("A", "Thing", "owner")
            raise RuntimeError("crash")
    assert manager.store.products() == [] and manager.audit.history() == []


# ---------- audit trail ----------

def test_changes_are_audited_and_redacted(manager):
    manager.audit.record("agent:x", "test", "thing", 1, token="abc", note=f"used {FAKE_TOKEN}")
    row = manager.audit.history()[0]
    assert (row["actor"], row["outcome"]) == ("agent:x", "ok")
    assert FAKE_TOKEN not in json.dumps(row) and row["details"]["token"] == MASK
    assert manager.audit.verify() == []


@pytest.mark.parametrize("sql", ["UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log"])
def test_audit_log_is_append_only(manager, sql):
    manager.audit.record("owner", "test", "thing", 1)
    with pytest.raises(sqlite3.IntegrityError):
        with manager.db.transaction() as c:
            c.execute(sql)


@pytest.mark.parametrize("sql", ["UPDATE audit_log SET actor = 'x' WHERE seq = 2",
                                 "DELETE FROM audit_log WHERE seq = 2"])
def test_tampering_is_noticed(manager, sql):
    for i in range(3):
        manager.audit.record("owner", "test", "thing", i)
    with manager.db.transaction() as c:
        c.execute("DROP TRIGGER audit_no_update")
        c.execute("DROP TRIGGER audit_no_delete")
        c.execute(sql)
    assert "2" in manager.audit.verify()[0]
    assert "altered" in " ".join(manager.status()["attention"])
