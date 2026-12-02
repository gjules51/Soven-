from soven.config import (
    SYSTEM_NAME,
    VERSION,
    DEBUG_MODE,
    HUMAN_APPROVAL_REQUIRED,
    AI_PROVIDERS,
    DEPARTMENTS,
)


def test_system_identity():
    assert SYSTEM_NAME == "SOVEN"
    assert VERSION == "0.1.0"


def test_safety_settings():
    assert HUMAN_APPROVAL_REQUIRED is True


def test_ai_providers():
    assert "openai" in AI_PROVIDERS
    assert "anthropic" in AI_PROVIDERS
    assert "google" in AI_PROVIDERS
    assert "xai" in AI_PROVIDERS


def test_departments():
    assert len(DEPARTMENTS) == 5