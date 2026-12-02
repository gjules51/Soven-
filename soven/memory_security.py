
"""SOVEN Memory Security
Validates memory content before it can be stored.
"""

import re


class MemorySecurityError(ValueError):
    """Raised when content violates memory security rules."""


class MemorySecurity:
    MAX_CONTENT_LENGTH = 12000

    SECRET_PATTERNS = [
        re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b"),
        re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b"),
        re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
        re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
        re.compile(
            r"\bBearer\s+[A-Za-z0-9._~+/=-]{12,}",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(password|passwd|api[_ -]?key|secret[_ -]?key)"
            r"\s*[:=]\s*\S+",
            re.IGNORECASE,
        ),
    ]

    def validate(self, content: str) -> bool:
        if not isinstance(content, str):
            raise MemorySecurityError("Memory content must be text.")

        content = content.strip()

        if not content:
            raise MemorySecurityError("Memory content cannot be empty.")

        if len(content) > self.MAX_CONTENT_LENGTH:
            raise MemorySecurityError(
                f"Memory exceeds the {self.MAX_CONTENT_LENGTH} character limit."
            )

        for pattern in self.SECRET_PATTERNS:
            if pattern.search(content):
                raise MemorySecurityError(
                    "Potential credential detected. This content cannot be saved."
                )

        return True
