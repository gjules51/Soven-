"""
Encrypted backups and safe restores.

A backup is copied, checked, then encrypted with the owner's public backup
key before it is written to the destination folder. SOVEN never uploads it:
the folder is one the owner chose (such as a USB drive).

Restoring turns back time, which is dangerous: an approval spent after the
backup would look unspent, and an order already placed would look unplaced.
So a restored database always starts paused, with every open approval expired.
"""

import os
import sqlite3
import tempfile
from pathlib import Path

import pyrage

from soven.commerce.audit import AuditTrail
from soven.commerce.clock import stamp, utc_now
from soven.commerce.database import CommerceDatabase
from soven.commerce.errors import CommerceError
from soven.commerce.keys import write_private
from soven.data_integrity import DataIntegrity

SUFFIX = ".db.age"


def encrypt_copy(plain_backup, folder, mode: str, public_key: str, moment) -> Path:
    """Encrypt a finished backup into folder. The folder must already exist:
    creating it could mean silently writing where a drive isn't plugged in."""

    folder = Path(folder)
    if not folder.is_dir():
        raise CommerceError(f"The backup folder {folder} isn't there (drive not connected?).")
    sealed = pyrage.encrypt(Path(plain_backup).read_bytes(),
                            [pyrage.x25519.Recipient.from_str(public_key)])
    name = stamp(moment).replace(":", "").replace("-", "").replace(".", "_")
    target = folder / f"soven-commerce-{mode}-{name}{SUFFIX}"
    partial = target.with_suffix(".partial")
    partial.unlink(missing_ok=True)
    write_private(partial, sealed)
    os.replace(partial, target)
    if target.read_bytes() != sealed:
        raise CommerceError(f"{target} did not read back correctly.")
    return target


def encrypted_copies(folder, mode: str) -> list[Path]:
    """Newest first."""

    return sorted(Path(folder).glob(f"soven-commerce-{mode}-*{SUFFIX}"), reverse=True)


def restore(backup, target, mode: str, identity=None, clock=utc_now) -> dict:
    """Check a backup and put it at target, which must not exist yet."""

    backup, target = Path(backup), Path(target)
    if not backup.is_file():
        raise CommerceError(f"No backup at {backup}.")
    if target.exists():
        raise CommerceError(f"{target} already exists. Move it aside first; "
                            "a restore never replaces a database.")
    data = backup.read_bytes()
    if backup.name.endswith(".age"):
        if identity is None:
            raise CommerceError("This backup is encrypted; the backup key is needed.")
        try:
            data = pyrage.decrypt(data, [identity])
        except pyrage.DecryptError as error:
            raise CommerceError("This key doesn't open this backup, or the file is damaged.") from error

    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # Everything is checked and made safe in a private folder beside the target.
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".restore-") as folder:
        work = Path(folder) / "restored.db"
        write_private(work, data)
        try:
            if not DataIntegrity(work).run_check()["healthy"]:
                raise CommerceError("The backup failed its health check.")
            _check_kind(work, mode)
            db = CommerceDatabase(work, mode)
            audit = AuditTrail(db, clock)
            problems = audit.verify()
            if problems:
                raise CommerceError(f"The backup's audit trail is damaged: {problems[0]}.")
            last = db.one("SELECT at FROM audit_log ORDER BY seq DESC LIMIT 1")
            with db.transaction() as c:
                expired = c.execute("UPDATE approval_requests SET status = 'expired' "
                                    "WHERE status IN ('pending','approved')").rowcount
                db.set_meta("paused", "restored from a backup; compare with Shopify and the "
                                      "supplier before resuming")
                audit.record("system", "backup.restore", "commerce", mode,
                             backup=backup.name, approvals_expired=expired)
        except sqlite3.Error as error:
            raise CommerceError("The backup isn't a usable commerce database.") from error
        os.link(work, target)  # fails if the target appeared meanwhile
    return {"path": str(target), "approvals_expired": expired,
            "last_record": last["at"] if last else None}


def _check_kind(path, mode: str) -> None:
    """Refuse other databases before CommerceDatabase would add tables to them."""

    connection = sqlite3.connect(path)
    try:
        row = connection.execute("SELECT value FROM commerce_meta WHERE key = 'mode'").fetchone()
    finally:
        connection.close()
    if row is None or row[0] != mode:
        raise CommerceError(f"This isn't a {mode} commerce backup.")
