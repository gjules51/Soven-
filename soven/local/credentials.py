"""
Credentials in the macOS Keychain.

Every credential is a generic password with service "SOVEN" and the
credential's name (e.g. YOUTUBE_REFRESH_TOKEN) as the account. Values are
read and written through the `keyring` library, which calls the macOS
Security framework directly: a value never appears in a command line,
file or log.
"""

from __future__ import annotations

import hashlib
import os
import sys
from pathlib import Path

SERVICE = "SOVEN"

# Every credential SOVEN uses (the former GitHub Actions secrets).
CREDENTIALS = {
    "ANTHROPIC_API_KEY": "Anthropic (scripts, research, review)",
    "OPENAI_API_KEY": "OpenAI (images, backup voice)",
    "ELEVENLABS_API_KEY": "ElevenLabs (narration)",
    "PEXELS_API_KEY": "Pexels (stock footage)",
    "OPENVERSE_TOKEN": "Openverse (music search)",
    "YOUTUBE_API_KEY": "YouTube Data API key (public stats)",
    "YOUTUBE_CLIENT_ID": "Lost Sheep YouTube OAuth client ID",
    "YOUTUBE_CLIENT_SECRET": "Lost Sheep YouTube OAuth client secret",
    "YOUTUBE_REFRESH_TOKEN": "Lost Sheep YouTube publishing login",
    "YOUTUBE_STATS_REFRESH_TOKEN": "Lost Sheep YouTube read-only stats login",
    "CLIPS_YOUTUBE_CLIENT_ID": "Averageklips YouTube OAuth client ID",
    "CLIPS_YOUTUBE_CLIENT_SECRET": "Averageklips YouTube OAuth client secret",
    "CLIPS_YOUTUBE_REFRESH_TOKEN": "Averageklips YouTube publishing login",
    "CLIPS_YOUTUBE_STATS_REFRESH_TOKEN": "Averageklips YouTube read-only stats login",
    "TIKTOK_CLIENT_KEY": "TikTok app client key",
    "TIKTOK_CLIENT_SECRET": "TikTok app client secret",
    "TIKTOK_REFRESH_TOKEN": "TikTok publishing login (Lost Sheep)",
    "BUFFER_API_KEY": "Buffer (Lost Sheep)",
    "BUFFER_CLIPS_API_KEY": "Buffer (Averageklips)",
}


class CredentialError(RuntimeError):
    pass


def _check_name(name: str) -> None:
    if name not in CREDENTIALS:
        raise CredentialError(f"Unknown credential {name!r}. Known: {', '.join(CREDENTIALS)}")


def _backend():
    """The macOS Keychain backend. Anything else (a plaintext file backend,
    or no backend) is refused rather than silently used."""

    try:
        import keyring
    except ImportError as error:
        raise CredentialError("The keyring package is missing: pip install -r requirements.txt") from error
    backend = keyring.get_keyring()
    module = type(backend).__module__
    if sys.platform == "darwin" and module.startswith("keyring.backends.macOS"):
        return backend
    if os.getenv("SOVEN_KEYRING_ANY") == "1":  # only for development on other systems
        return backend
    raise CredentialError(
        f"Refusing credential store {module}.{type(backend).__name__}: SOVEN keeps "
        "credentials only in the macOS Keychain.")


class Store:
    """Read and write SOVEN credentials. `backend` is for tests."""

    def __init__(self, backend=None):
        self._given = backend
        self._cache = None

    @property
    def backend(self):
        if self._cache is None:
            self._cache = self._given if self._given is not None else _backend()
        return self._cache

    def get(self, name: str) -> str:
        _check_name(name)
        value = self.backend.get_password(SERVICE, name)
        return (value or "").strip()

    def set(self, name: str, value: str) -> None:
        _check_name(name)
        value = (value or "").strip().strip("\"'").strip()
        if not value:
            raise CredentialError(f"Empty value for {name}; nothing saved.")
        self.backend.set_password(SERVICE, name, value)

    def delete(self, name: str) -> bool:
        _check_name(name)
        try:
            self.backend.delete_password(SERVICE, name)
            return True
        except Exception:  # keyring raises PasswordDeleteError when absent
            return False

    def load(self, names) -> dict:
        """{name: value} for the given names; "" when not stored."""

        return {name: self.get(name) for name in names}


def fingerprint(value: str) -> str:
    """Safe-to-print summary of a secret (length and a short hash)."""

    if not value:
        return "MISSING"
    return f"len={len(value)} sha={hashlib.sha256(value.encode()).hexdigest()[:8]}"


def plaintext_warnings(project_root: Path) -> list:
    """Places where credentials may still be stored in plaintext."""

    warnings = []
    env = project_root / ".env"
    if env.exists():
        from dotenv import dotenv_values

        found = sorted(k for k, v in dotenv_values(env).items() if k in CREDENTIALS and v)
        if found:
            warnings.append(f"{env} holds {', '.join(found)} in plaintext: move them with "
                            "`python -m soven.local set NAME`, then delete those lines.")
    for path in sorted(project_root.glob("youtube_token*.json")) + sorted(project_root.glob("client_secret*.json")):
        warnings.append(f"{path} is a plaintext credential file: once Keychain works, delete it.")
    return warnings
