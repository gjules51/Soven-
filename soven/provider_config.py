
"""
SOVEN Provider Configuration

Central configuration for AI providers,
models, capabilities, and task preferences.
"""


class ProviderConfig:

    DEFAULT_PROVIDERS = {
        "openai": {
            "enabled": False,
            "default_model": "gpt-6-luna",
            "capabilities": [
                "text", "reasoning", "coding", "research"
            ],
        },
        "anthropic": {
            "enabled": True,
            "default_model": "claude-opus-5-5",
            "capabilities": [
                "text", "reasoning", "coding", "research"
            ],
        },
        "google": {
            "enabled": False,
            "default_model": "gemini-3.8-flash",
            "capabilities": [
                "text", "reasoning", "coding", "research"
            ],
        },
        "xai": {
            "enabled": False,
            "default_model": "grok-4.7",
            "capabilities": [
                "text", "reasoning", "coding", "research"
            ],
        },
        "mock": {
            "enabled": False,
            "default_model": "mock-simulator",
            "capabilities": ["text"],
        },
        "backup": {
            "enabled": False,
            "default_model": "backup-simulator",
            "capabilities": ["text"],
        },
    }

    # Claude is the primary provider; others are fallbacks.
    DEFAULT_TASK_PREFERENCES = {
        "reasoning": ["anthropic", "openai", "google", "xai"],
        "coding": ["anthropic", "openai", "google", "xai"],
        "research": ["anthropic", "google", "openai", "xai"],
        "multimodal": ["google", "openai"],
        "social": ["anthropic", "xai", "openai", "google"],
        "content": ["anthropic", "openai", "google", "xai"],
    }

    def __init__(self):
        self.providers = {
            name: {
                **config,
                "capabilities": config["capabilities"].copy(),
            }
            for name, config in self.DEFAULT_PROVIDERS.items()
        }

        self.task_preferences = {
            task: providers.copy()
            for task, providers in self.DEFAULT_TASK_PREFERENCES.items()
        }

    def get_provider(self, provider_name):
        if provider_name not in self.providers:
            raise ValueError(f"Unknown provider: {provider_name}")

        return self.providers[provider_name]

    def enable_provider(self, provider_name):
        self.get_provider(provider_name)["enabled"] = True

    def disable_provider(self, provider_name):
        self.get_provider(provider_name)["enabled"] = False

    def get_enabled_providers(self):
        return [
            name
            for name, config in self.providers.items()
            if config["enabled"]
        ]

    def get_task_preferences(self, task_type):
        if task_type not in self.task_preferences:
            raise ValueError(f"Unknown task type: {task_type}")

        return self.task_preferences[task_type]

    def set_task_preferences(self, task_type, providers):
        if task_type not in self.task_preferences:
            raise ValueError(f"Unknown task type: {task_type}")

        if not isinstance(providers, list) or not providers:
            raise ValueError("Providers must be a non-empty list.")

        if len(providers) != len(set(providers)):
            raise ValueError("Provider preferences cannot contain duplicates.")

        for provider in providers:
            if provider not in self.providers:
                raise ValueError(f"Unknown provider: {provider}")

        self.task_preferences[task_type] = providers.copy()
