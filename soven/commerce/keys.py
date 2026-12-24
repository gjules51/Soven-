"""
Two keys only the owner can use, each in a file locked with a passphrase:

    owner key    signs decisions. SOVEN holds only the public half, so it can
                 check an approval but can't make one.
    backup key   opens encrypted backups. SOVEN holds only the public half, so
                 it can write a backup but can't read one back.

The files use the age format (https://age-encryption.org) through pyrage, so
the standard `age` program can open them, and the backups, without SOVEN.
"""

import base64
import os
from pathlib import Path

import pyrage
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (Ed25519PrivateKey,
                                                               Ed25519PublicKey)

from soven.commerce.errors import CommerceError, ConfigError
from soven.settings import PROJECT_ROOT

SHORTEST_PASSPHRASE = 12


class OwnerSigner:
    """The unlocked owner key. Exists only while the owner is deciding."""

    def __init__(self, key: Ed25519PrivateKey):
        self._key = key

    @classmethod
    def generate(cls) -> "OwnerSigner":
        return cls(Ed25519PrivateKey.generate())

    @property
    def public_key(self) -> str:
        return base64.b64encode(self._key.public_key().public_bytes_raw()).decode()

    def sign(self, message: bytes) -> str:
        return base64.b64encode(self._key.sign(message)).decode()


def signed_by(public_key: str, message: bytes, signature: str) -> bool:
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key, validate=True)).verify(
            base64.b64decode(signature, validate=True), message)
        return True
    except (InvalidSignature, ValueError):
        return False


def check_owner_public_key(text: str) -> str:
    try:
        if len(base64.b64decode(text, validate=True)) == 32:
            return text
    except ValueError:
        pass
    raise ConfigError("COMMERCE_OWNER_PUBLIC_KEY isn't a key made by setup-owner.")


def check_backup_public_key(text: str) -> str:
    try:
        pyrage.x25519.Recipient.from_str(text)
    except Exception as error:
        raise ConfigError("COMMERCE_BACKUP_PUBLIC_KEY isn't a key made by backup-key.") from error
    return text


# ---------- key files ----------

def create_owner_key(path, passphrase: str) -> str:
    """Make the owner key; returns the public half for the settings."""

    signer = OwnerSigner.generate()
    _write_locked(path, signer._key.private_bytes_raw(), passphrase)
    return signer.public_key


def unlock_owner_key(path, passphrase: str) -> OwnerSigner:
    return OwnerSigner(Ed25519PrivateKey.from_private_bytes(_read_locked(path, passphrase)))


def create_backup_key(path, passphrase: str) -> str:
    identity = pyrage.x25519.Identity.generate()
    _write_locked(path, f"{identity}\n".encode(), passphrase)
    return str(identity.to_public())


def unlock_backup_key(path, passphrase: str):
    return pyrage.x25519.Identity.from_str(_read_locked(path, passphrase).decode().strip())


def write_private(path, data: bytes) -> None:
    """A new file only this user can read. Never replaces one."""

    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())


def _write_locked(path, secret: bytes, passphrase: str) -> None:
    path = Path(path).expanduser().resolve()
    if path.is_relative_to(PROJECT_ROOT):
        raise CommerceError("Keep key files outside the repository, which is public.")
    if len(passphrase) < SHORTEST_PASSPHRASE:
        raise CommerceError(f"Use a passphrase of at least {SHORTEST_PASSPHRASE} characters.")
    if path.exists():
        raise CommerceError(f"{path} already exists; it was not replaced.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    write_private(path, pyrage.passphrase.encrypt(secret, passphrase))


def _read_locked(path, passphrase: str) -> bytes:
    path = Path(path).expanduser()
    if not path.is_file():
        raise CommerceError(f"No key file at {path}.")
    try:
        return pyrage.passphrase.decrypt(path.read_bytes(), passphrase)
    except pyrage.DecryptError as error:
        raise CommerceError("Wrong passphrase, or not a SOVEN key file.") from error
