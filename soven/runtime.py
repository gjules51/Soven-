
"""
SOVEN Runtime
Initializes providers, health tracking, and model routing.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.model_router import ModelRouter

from soven.openai_provider import OpenAIProvider
from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider


def create_runtime():
    """Build and return the SOVEN provider system."""

    manager = ProviderManager()
    health = ProviderHealth()

    # Register providers
    openai_provider = OpenAIProvider()
    mock_provider = MockProvider()
    backup_provider = BackupProvider()

    manager.register_provider(openai_provider)
    manager.register_provider(mock_provider)
    manager.register_provider(backup_provider)

    # Mark registered providers available to the router.
    health.mark_available("openai")
    health.mark_available("mock")
    health.mark_available("backup")

    # Initialize routing
    router = ModelRouter(manager, health)

    # Use real OpenAI as the preferred provider.
    router.routing_rules = {
        "reasoning": "openai",
        "coding": "openai",
        "research": "openai",
        "multimodal": "openai",
        "social": "openai",
    }

    # Use mock as a fallback if OpenAI fails.
    router.fallback_rules = {
        "openai": "mock",
        "mock": "backup",
    }

    return manager, health, router
