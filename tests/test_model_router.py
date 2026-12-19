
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


def _declining_mock(request_specific):
    class Declined(RuntimeError):
        pass

    Declined.request_specific = request_specific

    class Declining(MockProvider):
        def generate_response(self, prompt):
            raise Declined("Claude declined this request.")

    return Declining()


@pytest.mark.parametrize("request_specific, still_available", [(True, True), (False, False)])
def test_refusal_does_not_take_the_provider_out(request_specific, still_available):
    manager = ProviderManager()
    manager.register_provider(_declining_mock(request_specific))
    health = ProviderHealth()
    health.mark_available("mock")
    router = ModelRouter(manager, health)

    response = router.route("coding", "Test")

    assert "No available provider" in response
    assert router.last_error == "mock: Claude declined this request."
    assert health.is_available("mock") is still_available


def test_claude_refusal_is_request_specific():
    from soven.anthropic_provider import RequestSpecificError

    assert RequestSpecificError("x").request_specific is True
