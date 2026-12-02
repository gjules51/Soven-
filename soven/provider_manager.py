"""
SOVEN Provider Manager

Registers and manages AI providers.
"""

from soven.base_provider import BaseProvider


class ProviderManager:

    def __init__(self):
        self.providers = {}

    def register_provider(self, provider: BaseProvider):
        self.providers[provider.provider_name] = provider

    def get_provider(self, provider_name: str):
        if provider_name not in self.providers:
            raise ValueError(
                f"Provider '{provider_name}' is not registered."
            )

        return self.providers[provider_name]

    def list_providers(self):
        return list(self.providers.keys())