
"""
SOVEN Runtime
Connects providers, routing, persistent memory, and memory lifecycle.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.model_router import ModelRouter
from soven.memory_manager import MemoryManager
from soven.memory_lifecycle import MemoryLifecycle

from soven.openai_provider import OpenAIProvider
from soven.mock_provider import MockProvider
from soven.backup_provider import BackupProvider


class SovenRuntime:
    def __init__(self):
        self.manager = ProviderManager()
        self.health = ProviderHealth()
        self.memory = MemoryManager()

        # Connect memory lifecycle management to the main runtime.
        self.memory_lifecycle = MemoryLifecycle(self.memory)

        self._register_providers()
        self.router = ModelRouter(self.manager, self.health)

        self.router.routing_rules = {
            "reasoning": "openai",
            "coding": "openai",
            "research": "openai",
            "multimodal": "openai",
            "social": "openai",
        }

        self.router.fallback_rules = {
            "openai": "mock",
            "mock": "backup",
        }

    def _register_providers(self):
        self.manager.register_provider(OpenAIProvider())
        self.manager.register_provider(MockProvider())
        self.manager.register_provider(BackupProvider())

        self.health.mark_available("openai")
        self.health.mark_available("mock")
        self.health.mark_available("backup")

    def ask(self, task_type, prompt, use_memory=True):
        """Retrieve relevant memories and send the enriched request."""

        if use_memory:
            context = self.memory.build_context(prompt)

            if context:
                prompt = (
                    f"{context}\n\n"
                    f"CURRENT REQUEST:\n{prompt}"
                )

        return self.router.route(task_type, prompt)

    def review_memories(self, limit=500):
        """Review stored memories for duplicates and outdated entries."""
        return self.memory_lifecycle.review(limit=limit)

    def preview_memory_deletion(self, memory_id):
        """Preview a memory before requesting its deletion."""
        return self.memory_lifecycle.preview_deletion(memory_id)

    def delete_memory(self, memory_id, approved=False):
        """Delete a memory only when approval is explicitly supplied."""
        return self.memory_lifecycle.delete_approved(
            memory_id,
            approved=approved,
        )


def create_runtime():
    return SovenRuntime()
