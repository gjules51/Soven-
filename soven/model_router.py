
"""
SOVEN Model Router

Routes tasks to preferred AI providers,
handles approved fallbacks, and records routing history.
"""

from soven.provider_manager import ProviderManager
from soven.provider_health import ProviderHealth


class ModelRouter:

    def __init__(
        self,
        manager: ProviderManager,
        health: ProviderHealth
    ):
        self.manager = manager
        self.health = health

        self.routing_history = []

        self.routing_rules = {
            "reasoning": "mock",
            "coding": "mock",
            "research": "mock",
            "multimodal": "mock",
            "social": "mock",
        }

        self.fallback_rules = {
            "mock": "backup",
        }

    def route(self, task_type: str, prompt: str) -> str:

        if task_type not in self.routing_rules:
            raise ValueError(f"Unknown task type: {task_type}")

        preferred = self.routing_rules[task_type]
        fallback = self.fallback_rules.get(preferred)

        if self.health.is_available(preferred):
            try:
                provider = self.manager.get_provider(preferred)
                response = provider.generate_response(prompt)

                self.routing_history.append({
                    "task_type": task_type,
                    "provider": preferred,
                    "status": "success"
                })

                return response

            except Exception as error:
                print(f"Preferred provider failed: {error}")

        if fallback and self.health.is_available(fallback):
            try:
                provider = self.manager.get_provider(fallback)
                response = provider.generate_response(prompt)

                self.routing_history.append({
                    "task_type": task_type,
                    "provider": fallback,
                    "status": "fallback_success"
                })

                print(f"Switching to {fallback}")
                return response

            except Exception as error:
                print(f"Fallback provider failed: {error}")

        self.routing_history.append({
            "task_type": task_type,
            "provider": None,
            "status": "unavailable"
        })

        return "No available provider could handle this request."
