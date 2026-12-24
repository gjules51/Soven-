"""
Keeps credentials and customer details out of logs, the audit trail, job
payloads and approval requests.

redact() cleans what is written for people to read. assert_clean() refuses
data that must be stored exactly as given (an approval has to show the owner
precisely what will happen, so it can't be silently altered).
"""

import os
import re

from soven.commerce.config import SECRET_NAMES
from soven.commerce.errors import SensitiveData
from soven.memory_security import MemorySecurity

MASK = "[redacted]"

_KEYS = re.compile(
    r"token|secret|passw|api[_-]?key|authorization|credential|cookie|hmac"
    r"|e-?mail|phone|address|first_?name|last_?name|customer_?name|card_?number",
    re.IGNORECASE)

# Any other setting that looks like a credential: SOVEN's other keys share the process.
_SECRET_NAME = re.compile(r"(?<!PUBLIC_)(?:KEY|TOKEN|SECRET|PASSWORD)$")

_TEXT = [
    re.compile(r"AGE-SECRET-KEY-1[A-Z0-9]+"),                      # backup key
    re.compile(r"\bshp[a-z]{2,3}_[A-Za-z0-9]{8,}"),               # Shopify tokens
    re.compile(r"(?i)\b(?:x-shopify-access-token|authorization)\b\W{1,4}(?:(?:basic|bearer)\s+)?\S+"),
    re.compile(r"(?i)\b(?:client_secret|access_token|refresh_token)\b\W{1,4}[^\s&\"',}]+"),
    re.compile(r"(?<=://)[^/\s:@]+:[^/\s@]+(?=@)"),                # user:password@host
    *MemorySecurity.SECRET_PATTERNS,
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"),  # email address
]


def redact_text(text: str) -> str:
    for name, value in os.environ.items():
        if len(value) >= (6 if name in SECRET_NAMES else 16) and (
                name in SECRET_NAMES or _SECRET_NAME.search(name)):
            text = text.replace(value, MASK)
    for pattern in _TEXT:
        text = pattern.sub(MASK, text)
    return text


def redact(value):
    """A copy of JSON-like data with sensitive keys and text masked."""

    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {redact_text(str(k)): MASK if _KEYS.search(str(k)) and v not in (None, "") else redact(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    return value


def assert_clean(value, what: str) -> None:
    normal = _plain(value)
    if redact(normal) != normal:
        raise SensitiveData(f"{what} contains a credential or customer detail; "
                            "store a reference (such as the order id) instead.")


def _plain(value):
    if isinstance(value, dict):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value
