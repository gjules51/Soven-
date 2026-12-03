
"""
SOVEN Core
Initializes the system and registers available AI providers.
"""

from soven.config import (
    SYSTEM_NAME,
    VERSION,
    DEBUG_MODE,
    HUMAN_APPROVAL_REQUIRED,
    AI_PROVIDERS,
    DEPARTMENTS,
)

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.model_router import ModelRouter

from soven.anthropic_provider import AnthropicProvider
from soven.openai_provider import OpenAIProvider
from soven.settings import settings
from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider


def build_system():
    """Build and connect SOVEN's core components."""

    manager = ProviderManager()
    health = ProviderHealth()

    # Claude is the primary provider; OpenAI is optional.
    if settings.ANTHROPIC_API_KEY:
        manager.register_provider(AnthropicProvider())
        health.mark_available("anthropic")

    if settings.OPENAI_API_KEY:
        manager.register_provider(OpenAIProvider())
        health.mark_available("openai")

    # Register testing providers.
    manager.register_provider(MockProvider())
    manager.register_provider(BackupProvider())

    router = ModelRouter(manager, health)

    return manager, health, router


def initialize():
    print(f"{SYSTEM_NAME} system initialized.")
    print(f"Version: {VERSION}")
    print(f"Debug mode: {DEBUG_MODE}")
    print(f"Human approval required: {HUMAN_APPROVAL_REQUIRED}")
    print(f"Configured AI providers: {', '.join(AI_PROVIDERS)}")
    print(f"Departments: {', '.join(DEPARTMENTS)}")

    manager, health, router = build_system()

    print(f"Registered providers: {', '.join(manager.list_providers())}")

    return manager, health, router


if __name__ == "__main__":
    initialize()
