
"""
SOVEN Provider Manager

Registers, discovers, and manages AI providers.
"""

from soven.base_provider import BaseProvider


class ProviderManager:
    def __init__(self):
        self.providers = {}

    def register_provider(self, provider: BaseProvider):
        if not isinstance(provider, BaseProvider):
            raise TypeError(
                "Provider must inherit from BaseProvider."
            )

        if provider.provider_name in self.providers:
            raise ValueError(
                f"Provider '{provider.provider_name}' is already registered."
            )

        self.providers[provider.provider_name] = provider

    def get_provider(self, provider_name: str):
        if provider_name not in self.providers:
            raise ValueError(
                f"Provider '{provider_name}' is not registered."
            )

        return self.providers[provider_name]

    def list_providers(self):
        return list(self.providers.keys())

    def find_by_capability(self, capability: str):
        """Return registered providers supporting a capability."""
        return [
            provider
            for provider in self.providers.values()
            if provider.supports(capability)
        ]

    def get_provider_info(self):
        """Return configuration information for every provider."""
        return {
            name: provider.get_info()
            for name, provider in self.providers.items()
        }
