
"""
SOVEN Anthropic Provider

Real Claude integration using the official Anthropic Python SDK.
"""

from anthropic import Anthropic

from soven.base_provider import BaseProvider
from soven.settings import settings


class AnthropicProvider(BaseProvider):

    def __init__(self, model: str = "claude-sonnet-4-6"):
        if not settings.ANTHROPIC_API_KEY:
            raise RuntimeError(
                "ANTHROPIC_API_KEY is missing. "
                "Check the project root .env file."
            )

        super().__init__(
            provider_name="anthropic",
            model=model,
            capabilities=[
                "text",
                "reasoning",
                "coding",
                "research",
            ],
        )

        self.client = Anthropic(
            api_key=settings.ANTHROPIC_API_KEY,
            timeout=30.0,
            max_retries=0,
        )

    def generate_response(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self.client.messages.create(
            model=self.model,
            max_tokens=500,
            messages=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
        )

        text_blocks = [
            block.text
            for block in response.content
            if getattr(block, "type", None) == "text"
        ]

        if not text_blocks:
            raise RuntimeError(
                "Anthropic returned no text content."
            )

        return "\n".join(text_blocks)
