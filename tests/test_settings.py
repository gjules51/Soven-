from soven.settings import settings


def test_system_name():
    assert settings.SYSTEM_NAME == "SOVEN"


def test_default_environment():
    assert settings.ENVIRONMENT == "development"


def test_default_log_level():
    assert settings.LOG_LEVEL == "INFO"


def test_api_keys_are_loaded_as_optional():
    assert (
        settings.OPENAI_API_KEY is None
        or isinstance(settings.OPENAI_API_KEY, str)
    )

    assert (
        settings.ANTHROPIC_API_KEY is None
        or isinstance(settings.ANTHROPIC_API_KEY, str)
    )

    assert (
        settings.GEMINI_API_KEY is None
        or isinstance(settings.GEMINI_API_KEY, str)
    )

    assert (
        settings.XAI_API_KEY is None
        or isinstance(settings.XAI_API_KEY, str)
    )