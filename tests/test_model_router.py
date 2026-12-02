
import pytest

from soven.provider_manager import ProviderManager
from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider
from soven.provider_health import ProviderHealth
from soven.model_router import ModelRouter


def test_preferred_provider_works():
    manager = ProviderManager()
    manager.register_provider(MockProvider())

    health = ProviderHealth()
    health.mark_available("mock")

    router = ModelRouter(manager, health)

    response = router.route("coding", "Build SOVEN")

    assert "[MOCK AI RESPONSE]" in response


def test_fallback_provider_works():
    manager = ProviderManager()
    manager.register_provider(BackupProvider())

    health = ProviderHealth()
    health.mark_available("backup")

    router = ModelRouter(manager, health)

    response = router.route("coding", "Build SOVEN")

    assert "[BACKUP RESPONSE]" in response


def test_unknown_task_is_rejected():
    manager = ProviderManager()
    health = ProviderHealth()

    router = ModelRouter(manager, health)

    with pytest.raises(ValueError):
        router.route("unknown", "Test")


def test_no_available_provider():
    manager = ProviderManager()
    health = ProviderHealth()

    router = ModelRouter(manager, health)

    response = router.route("coding", "Test")

    assert "No available provider" in response
