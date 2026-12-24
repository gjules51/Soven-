"""Encrypted backups, and restoring them for real."""

import sqlite3
import stat

import pyrage
import pytest

from soven.commerce import __main__ as cli
from soven.commerce import approvals as gate
from soven.commerce.backups import encrypted_copies, restore
from soven.commerce.errors import CommerceError
from soven.commerce.keys import create_backup_key, unlock_backup_key

PRICE = dict(action=gate.CHANGE_PRICE, entity_type="product", entity_id=1, payload={"to": 2499})


@pytest.fixture
def key():
    return pyrage.x25519.Identity.generate()


@pytest.fixture
def shop(make_manager, tmp_path, key):
    """A manager with an encrypted backup folder and some records."""

    drive = tmp_path / "drive"
    drive.mkdir()
    manager = make_manager(backup_dir=drive, backup_public_key=str(key.to_public()))
    manager.store.add_product("SECRET-SKU", "Flat mop", "agent:x")
    return manager


def newest(shop):
    shop.backup()
    return encrypted_copies(shop.config.backup_dir, "mock")[0]


def test_round_trip(shop, key, make_manager, tmp_path, clock):
    file = newest(shop)
    assert b"SQLite" not in file.read_bytes() and b"SECRET-SKU" not in file.read_bytes()
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    target = tmp_path / "new" / "commerce.db"
    restore(file, target, "mock", key, clock)
    back = make_manager(database_path=target)
    assert [p["sku"] for p in back.store.products()] == ["SECRET-SKU"]
    assert back.audit.verify() == [] and stat.S_IMODE(target.stat().st_mode) == 0o600
    assert [p.name for p in target.parent.iterdir()] == ["commerce.db"]    # nothing left behind


def test_restoring_cannot_revive_an_approval(shop, key, make_manager, tmp_path, clock):
    request = shop.approvals.request(summary="s", requested_by="agent:x", **PRICE)["id"]
    shop.approvals.approve(request, shop.owner)
    file = newest(shop)                                  # taken while still unspent
    shop.approvals.consume(request, used_by="agent:x", **PRICE)
    result = restore(file, tmp_path / "back.db", "mock", key, clock)
    back = make_manager(database_path=tmp_path / "back.db")
    assert result["approvals_expired"] == 1
    assert "restored" in back.control.paused() and back.run_due()["paused"]
    back.control.resume(back.owner)
    with pytest.raises(PermissionError):
        back.approvals.consume(request, used_by="agent:x", **PRICE)


def test_plain_local_backups_restore_the_same_way(shop, tmp_path, clock):
    restore(shop.backup(), tmp_path / "back.db", "mock", clock=clock)
    assert (tmp_path / "back.db").exists()


def test_never_replaces_a_database(shop, key):
    with pytest.raises(CommerceError, match="already exists"):
        restore(newest(shop), shop.config.database_path, "mock", key)


def test_wrong_key_damage_and_wrong_mode_are_refused(shop, key, tmp_path):
    file, target = newest(shop), tmp_path / "t.db"
    with pytest.raises(CommerceError):
        restore(file, target, "mock", pyrage.x25519.Identity.generate())
    with pytest.raises(CommerceError):
        restore(file, target, "mock", None)
    with pytest.raises(CommerceError):
        restore(file, target, "sandbox", key)
    data = bytearray(file.read_bytes())
    data[-20] ^= 1
    file.write_bytes(data)
    with pytest.raises(CommerceError):
        restore(file, target, "mock", key)
    assert not target.exists()


def test_other_files_and_altered_backups_are_refused(shop, tmp_path):
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE x (a)")
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database" * 100)
    altered = shop.backup()
    connection = sqlite3.connect(altered)
    connection.executescript("DROP TRIGGER audit_no_update; UPDATE audit_log SET actor = 'x';")
    connection.close()
    for file in (other, junk, altered):
        with pytest.raises(CommerceError):
            restore(file, tmp_path / "t.db", "mock")
    assert not (tmp_path / "t.db").exists()


def test_a_missing_drive_is_reported_not_created(make_manager, tmp_path, key):
    manager = make_manager(backup_dir=tmp_path / "unplugged", backup_public_key=str(key.to_public()))
    with pytest.raises(CommerceError, match="isn't there"):
        manager.backup()
    assert not (tmp_path / "unplugged").exists()
    assert "late" in " ".join(manager.status()["attention"])


def test_late_backups_need_attention(shop, clock):
    shop.backup()
    assert "backup" not in " ".join(shop.status()["attention"])
    clock.forward(days=3)
    assert "late" in " ".join(shop.status()["attention"])


def test_old_encrypted_copies_are_pruned(shop, clock, monkeypatch):
    monkeypatch.setattr("soven.commerce.manager.BACKUPS_KEPT", 2)
    keep = shop.config.backup_dir / "holiday-photos.zip"
    keep.touch()
    for _ in range(4):
        shop.backup()
        clock.forward(days=1)
    assert len(encrypted_copies(shop.config.backup_dir, "mock")) == 2 and keep.exists()


def test_backup_key_file(tmp_path):
    public = create_backup_key(tmp_path / "k.age", "a long passphrase")
    assert str(unlock_backup_key(tmp_path / "k.age", "a long passphrase").to_public()) == public


def test_cli_restores_an_encrypted_backup(shop, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin.isatty", lambda: True, raising=False)
    monkeypatch.setattr("getpass.getpass", lambda _: "a long passphrase")
    monkeypatch.setenv("COMMERCE_MODE", "mock")
    assert cli.main(["backup-key", "--to", str(tmp_path / "k.age")]) == 0
    key = unlock_backup_key(tmp_path / "k.age", "a long passphrase")
    file = shop.config.backup_dir / "copy.db.age"
    with open(shop.backup(), "rb") as plain:
        file.write_bytes(pyrage.encrypt(plain.read(), [key.to_public()]))
    target = str(tmp_path / "cli.db")
    assert cli.main(["restore", str(file), "--key", str(tmp_path / "k.age"), "--to", target]) == 0
    assert "paused" in capsys.readouterr().out
    assert cli.main(["restore", str(file), "--key", str(tmp_path / "k.age"), "--to", target]) == 2
