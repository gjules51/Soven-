
import pytest

from soven.memory_security import (
    MemorySecurity,
    MemorySecurityError,
)


def test_allows_normal_memory():
    security = MemorySecurity()

    assert security.validate(
        "SOVEN coordinates multiple AI models and agents."
    )


def test_rejects_empty_memory():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate("   ")


def test_rejects_api_key():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate(
            "My API key is sk-123456789012345678901234567890"
        )


def test_rejects_password():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate("password=my-secret-password")


def test_rejects_private_key():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate(
            "-----BEGIN PRIVATE KEY-----"
        )


def test_rejects_oversized_memory():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate("A" * 12001)


def test_rejects_non_text_content():
    security = MemorySecurity()

    with pytest.raises(MemorySecurityError):
        security.validate(None)
