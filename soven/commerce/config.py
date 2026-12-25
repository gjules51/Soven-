"""
Commerce settings, read from environment variables (or the root .env file).

A malformed setting stops startup with a clear message instead of quietly
becoming a default: these values limit spending. Credential values are never
part of the config object; it only knows whether they are present.
"""

import os
import re
from dataclasses import dataclass
from pathlib import Path

from soven.commerce.errors import ConfigError
from soven.commerce.keys import check_backup_public_key, check_owner_public_key
from soven.commerce.money import to_cents
from soven.settings import PROJECT_ROOT  # importing it also loads .env

DATA_DIR = PROJECT_ROOT / "data"

# mock: simulated services only. sandbox: a Shopify development store (Phase 3).
MODES = ("mock", "sandbox")

SHOPIFY_CREDENTIALS = ("SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET")
# Every credential commerce may hold; redaction.py removes their values from text.
SECRET_NAMES = SHOPIFY_CREDENTIALS + ("SHOPIFY_ACCESS_TOKEN",)


@dataclass(frozen=True)
class CommerceConfig:
    mode: str = "mock"
    paused: bool = False
    database_path: Path = DATA_DIR / "commerce" / "mock.db"
    max_action_cents: int = 10_000   # no single money action above this, even if approved
    approval_ttl_hours: int = 72
    job_max_attempts: int = 5
    shopify_store: str = ""
    shopify_credentials_present: bool = False
    owner_public_key: str = ""       # checks the owner's signature; "" = nothing can be approved
    owner_key_path: Path = Path("~/.config/soven/commerce-owner.key.age")
    backup_public_key: str = ""      # "" = no encrypted backups
    backup_dir: Path | None = None   # where encrypted backups go, such as a USB drive
    brand: str = "GREY EVERSTEAD"
    currency: str = "USD"


def _flag(env, name: str) -> bool:
    value = (env.get(name) or "0").strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ConfigError(f"{name} must be 0 or 1.")


def _whole(env, name: str, default: int, low: int, high: int) -> int:
    text = (env.get(name) or "").strip()
    if not text:
        return default
    if not text.isdecimal() or not low <= int(text) <= high:
        raise ConfigError(f"{name} must be a whole number from {low} to {high}.")
    return int(text)


def _place(env, name: str) -> Path | None:
    text = (env.get(name) or "").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    path = (path if path.is_absolute() else PROJECT_ROOT / path).resolve()
    # Business records never go in git, and only data/ is ignored by git.
    if path.is_relative_to(PROJECT_ROOT) and not path.is_relative_to(DATA_DIR):
        raise ConfigError(f"{name} inside the repository must be under data/, "
                          "so business records are never committed.")
    return path


def load_config(env=None) -> CommerceConfig:
    env = os.environ if env is None else env
    mode = (env.get("COMMERCE_MODE") or "mock").strip().lower()
    if mode == "live":
        raise ConfigError("COMMERCE_MODE=live is not available: no real integration "
                          "has been built and tested yet.")
    if mode not in MODES:
        raise ConfigError(f"COMMERCE_MODE must be one of: {', '.join(MODES)}.")

    store = (env.get("SHOPIFY_STORE_DOMAIN") or "").strip().lower()
    if store and not re.fullmatch(r"[a-z0-9][a-z0-9-]*\.myshopify\.com", store):
        raise ConfigError("SHOPIFY_STORE_DOMAIN must look like your-store.myshopify.com "
                          "(not the public domain).")
    try:
        cap = to_cents((env.get("COMMERCE_MAX_ACTION_USD") or "100").strip())
    except ValueError as exc:
        raise ConfigError("COMMERCE_MAX_ACTION_USD must be dollars, like 100 or 49.99.") from exc
    if cap < 0:
        raise ConfigError("COMMERCE_MAX_ACTION_USD can't be negative.")

    owner_key = (env.get("COMMERCE_OWNER_PUBLIC_KEY") or "").strip()
    backup_key = (env.get("COMMERCE_BACKUP_PUBLIC_KEY") or "").strip()
    backup_dir = _place(env, "COMMERCE_BACKUP_DIR")
    if bool(backup_key) != bool(backup_dir):
        raise ConfigError("Set COMMERCE_BACKUP_PUBLIC_KEY and COMMERCE_BACKUP_DIR together.")

    return CommerceConfig(
        mode=mode,
        paused=_flag(env, "COMMERCE_PAUSED"),
        database_path=_place(env, "COMMERCE_DB_PATH") or DATA_DIR / "commerce" / f"{mode}.db",
        max_action_cents=cap,
        approval_ttl_hours=_whole(env, "COMMERCE_APPROVAL_TTL_HOURS", 72, 1, 720),
        job_max_attempts=_whole(env, "COMMERCE_JOB_MAX_ATTEMPTS", 5, 1, 20),
        shopify_store=store,
        owner_public_key=check_owner_public_key(owner_key) if owner_key else "",
        owner_key_path=Path(env.get("COMMERCE_OWNER_KEY_FILE")
                            or CommerceConfig.owner_key_path).expanduser(),
        backup_public_key=check_backup_public_key(backup_key) if backup_key else "",
        backup_dir=backup_dir,
        shopify_credentials_present=all(env.get(n) for n in SHOPIFY_CREDENTIALS),
    )
