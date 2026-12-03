"""
SOVEN Runtime

Connects AI providers, configuration, intelligent routing,
persistent memory, and memory lifecycle management.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.provider_config import ProviderConfig
from soven.model_router import ModelRouter
from soven.memory_manager import MemoryManager
from soven.memory_lifecycle import MemoryLifecycle

from soven.openai_provider import OpenAIProvider
from soven.anthropic_provider import AnthropicProvider
from soven.gemini_provider import GeminiProvider
from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider

from soven.settings import settings


class SovenRuntime:

    def __init__(self):
        self.manager = ProviderManager()
        self.health = ProviderHealth()
        self.provider_config = ProviderConfig()

        self.memory = MemoryManager()
        self.memory_lifecycle = MemoryLifecycle(self.memory)

        self._register_providers()

        self.router = ModelRouter(
            manager=self.manager,
            health=self.health,
            config=self.provider_config,
        )

        self.router.fallback_rules = {
            "anthropic": "openai",
            "openai": "google",
            "google": "mock",
            "mock": "backup",
        }

    def _register_providers(self):
        """Register providers whose credentials are configured.

        Claude (Anthropic) is the primary provider.
        """

        if settings.ANTHROPIC_API_KEY:
            anthropic_model = self.provider_config.get_provider(
                "anthropic"
            )["default_model"]

            self.manager.register_provider(
                AnthropicProvider(model=anthropic_model)
            )

            self.provider_config.enable_provider("anthropic")
            self.health.mark_available("anthropic")
        else:
            self.provider_config.disable_provider("anthropic")

        if settings.OPENAI_API_KEY:
            # Long-form scripts need room: allow long outputs.
            self.manager.register_provider(
                OpenAIProvider(max_output_tokens=16000)
            )
            self.provider_config.enable_provider("openai")
            self.health.mark_available("openai")

        if settings.GEMINI_API_KEY:
            gemini_model = self.provider_config.get_provider(
                "google"
            )["default_model"]

            self.manager.register_provider(
                GeminiProvider(model=gemini_model)
            )

            self.provider_config.enable_provider("google")
            self.health.mark_available("google")

        self.manager.register_provider(MockProvider())
        self.manager.register_provider(BackupProvider())

        self.health.mark_available("mock")
        self.health.mark_available("backup")

    def ask(self, task_type, prompt, use_memory=True):
        """Retrieve relevant memories and route a request."""

        if use_memory:
            context = self.memory.build_context(prompt)

            if context:
                prompt = (
                    f"{context}\n\n"
                    f"CURRENT REQUEST:\n{prompt}"
                )

        return self.router.route(task_type, prompt)

    def review_memories(self, limit=500):
        return self.memory_lifecycle.review(limit=limit)

    def preview_memory_deletion(self, memory_id):
        return self.memory_lifecycle.preview_deletion(memory_id)

    def delete_memory(self, memory_id, approved=False):
        return self.memory_lifecycle.delete_approved(
            memory_id,
            approved=approved,
        )

    def list_providers(self):
        return self.manager.list_providers()

    def get_provider_information(self):
        return self.manager.get_provider_info()

    def get_enabled_providers(self):
        return self.provider_config.get_enabled_providers()

    def get_routing_history(self):
        return self.router.routing_history.copy()


def create_runtime():
    return SovenRuntime()