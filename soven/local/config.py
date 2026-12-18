"""
Non-secret settings (the former GitHub Actions variables).

    config/soven.env         shared settings, version-controlled
    config/soven.local.env   this Mac only (not committed), wins over the above

Credentials are refused here: they belong in the Keychain.
"""

from __future__ import annotations

import re
from pathlib import Path

from soven.local.credentials import CREDENTIALS

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
CONFIG_DIR = PROJECT_ROOT / "config"
SHARED = CONFIG_DIR / "soven.env"
LOCAL = CONFIG_DIR / "soven.local.env"
SECRET_LOOKING = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)S?$")

# Local-only switches (not GitHub variables).
LOCAL_SWITCHES = {
    "SOVEN_LOCAL_PUBLISHING": "0",  # 1 = this Mac is the publisher (after cutover)
    "SOVEN_GIT_PUSH": "1",          # 0 = commit stats locally, don't push
}


class ConfigError(RuntimeError):
    pass


def _parse(path: Path) -> dict:
    from dotenv import dotenv_values

    if not path.exists():
        return {}
    values = {}
    for key, value in dotenv_values(path).items():
        if key in CREDENTIALS or SECRET_LOOKING.search(key):
            raise ConfigError(f"{path.name}: {key} looks like a credential. Store it with "
                              f"`python -m soven.local set {key}` and remove it from the file.")
        values[key] = (value or "").strip()
    return values


def load(shared: Path = SHARED, local: Path = LOCAL) -> dict:
    values = dict(LOCAL_SWITCHES)
    shared_values = _parse(shared)
    misplaced = sorted(set(shared_values) & set(LOCAL_SWITCHES))
    if misplaced:
        raise ConfigError(f"{', '.join(misplaced)} belong in {local.name} (this Mac only), "
                          f"not in the committed {shared.name}.")
    values.update(shared_values)
    values.update(_parse(local))
    return values


def enabled(config: dict, name: str) -> bool:
    return (config.get(name) or "").strip().lower() in ("1", "true", "yes", "on")
