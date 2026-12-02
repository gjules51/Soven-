"""
SOVEN Provider Interface

Defines the standard communication structure
that all AI providers must follow.
"""

from abc import ABC, abstractmethod


class BaseProvider(ABC):
    """Common interface for all AI providers."""

    def __init__(self, provider_name: str):
        self.provider_name = provider_name

    @abstractmethod
    def generate_response(self, prompt: str) -> str:
        """Generate a response from an AI provider."""
        pass