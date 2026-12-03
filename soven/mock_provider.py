"""
SOVEN Mock Provider

Simulates an AI provider for architecture testing.
"""

from soven.base_provider import BaseProvider


class MockProvider(BaseProvider):
    """A simulated AI provider."""

    def __init__(self):
        super().__init__(
            provider_name="mock",
            model="mock-simulator",
            capabilities=["text"],
        )

        self.measurement_source = "synthetic"

    def generate_response(self, prompt: str) -> str:
        return f"[MOCK AI RESPONSE] I received your prompt: {prompt}"