
"""
SOVEN Base Embedding Provider

Defines the common interface for all embedding providers.
Specific providers must implement the embed method.
"""

from abc import ABC, abstractmethod


class BaseEmbeddingProvider(ABC):
    """Abstract interface for embedding providers."""

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        """Convert text into a numerical embedding vector."""
        raise NotImplementedError
