"""
SOVEN Model Router

Routes tasks using provider preferences, capabilities,
availability, fallback relationships, and persistent logging.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth
from soven.provider_config import ProviderConfig
from soven.routing_log import RoutingLog


class ModelRouter:

    def __init__(
        self,
        manager: ProviderManager,
        health: ProviderHealth,
        config: ProviderConfig = None,
        routing_log: RoutingLog = None,
    ):
        self.manager = manager
        self.health = health
        self.config = config
        self.routing_history = []
        self.routing_log = routing_log or RoutingLog()

        self.routing_rules = {
            "reasoning": "mock",
            "coding": "mock",
            "research": "mock",
            "multimodal": "mock",
            "social": "mock",
            "content": "mock",
        }

        self.capability_rules = {
            "reasoning": "text",
            "coding": "text",
            "research": "text",
            "social": "text",
            "content": "text",
            "multimodal": "vision",
        }

        self.fallback_rules = {
            "mock": "backup",
        }

    def _record(
        self,
        task_type,
        provider,
        capability,
        status,
        error=None,
    ):
        entry = {
            "task_type": task_type,
            "provider": provider,
            "capability": capability,
            "status": status,
        }

        if error is not None:
            entry["error"] = str(error)

        self.routing_history.append(entry)

        self.routing_log.record(
            task=task_type,
            provider=provider or "none",
            reason=status if error is None else f"{status}: {error}",
        )

    def _get_provider_chain(self, task_type):
        """Build preferred providers followed by fallbacks."""

        if self.config is not None:
            preferred = self.config.get_task_preferences(task_type)
        else:
            preferred = [self.routing_rules[task_type]]

        chain = []
        visited = set()

        def add(name):
            if not name or name in visited:
                return

            visited.add(name)
            chain.append(name)

        # Add configured preferred providers.
        for name in preferred:
            if self.config is not None:
                provider_config = self.config.get_provider(name)

                if not provider_config["enabled"]:
                    continue

            add(name)

        # Add fallback providers without assuming they exist
        # in the external provider configuration.
        index = 0

        while index < len(chain):
            name = chain[index]
            fallback = self.fallback_rules.get(name)

            if fallback:
                if (
                    self.config is not None
                    and fallback in self.config.providers
                ):
                    fallback_config = self.config.get_provider(fallback)

                    if not fallback_config["enabled"]:
                        index += 1
                        continue

                add(fallback)

            index += 1

        return chain

    def route(self, task_type: str, prompt: str) -> str:
        """Select a suitable provider and execute a request."""

        if task_type not in self.capability_rules:
            raise ValueError(f"Unknown task type: {task_type}")

        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        required_capability = self.capability_rules[task_type]
        provider_chain = self._get_provider_chain(task_type)

        for index, provider_name in enumerate(provider_chain):

            if not self.health.is_available(provider_name):
                self._record(
                    task_type,
                    provider_name,
                    required_capability,
                    "unavailable",
                )
                continue

            try:
                provider = self.manager.get_provider(provider_name)

                if not provider.supports(required_capability):
                    self._record(
                        task_type,
                        provider_name,
                        required_capability,
                        "unsupported_capability",
                    )
                    continue

                response = provider.generate_response(prompt)

                self.health.mark_available(provider_name)

                self._record(
                    task_type,
                    provider_name,
                    required_capability,
                    "success" if index == 0 else "fallback_success",
                )

                return response

            except Exception as error:
                self.health.mark_unavailable(provider_name)

                self._record(
                    task_type,
                    provider_name,
                    required_capability,
                    "failed",
                    error,
                )

        self._record(
            task_type,
            None,
            required_capability,
            "no_provider_available",
        )

        return "No available provider could handle this request."

    def get_persistent_history(self):
        return self.routing_log.get_entries()