
"""
SOVEN Base Provider Interface

Defines the standard contract for all AI providers.
"""

from abc import ABC, abstractmethod


class BaseProvider(ABC):
    """Common interface that all AI providers must implement."""

    def __init__(
        self,
        provider_name: str,
        model: str,
        capabilities=None,
    ):
        self.provider_name = provider_name
        self.model = model
        self.capabilities = set(capabilities or ["text"])

    @abstractmethod
    def generate_response(self, prompt: str) -> str:
        """Generate a text response from the provider."""
        raise NotImplementedError

    def supports(self, capability: str) -> bool:
        """Check whether this provider supports a capability."""
        return capability in self.capabilities

    def get_info(self) -> dict:
        """Return provider configuration information."""
        return {
            "provider": self.provider_name,
            "model": self.model,
            "capabilities": sorted(self.capabilities),
        }
