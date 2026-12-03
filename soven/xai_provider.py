
"""
SOVEN xAI Provider

Connects SOVEN to xAI's Grok models through
the official xAI Responses API.
"""

from openai import OpenAI

from soven.base_provider import BaseProvider
from soven.settings import settings


class XAIProvider(BaseProvider):

    def __init__(self, model="grok-4.7"):
        if not settings.XAI_API_KEY:
            raise RuntimeError("xAI API key is missing")

        super().__init__(
            provider_name="xai",
            model=model,
            capabilities=[
                "text",
                "reasoning",
                "coding",
                "research",
            ],
        )

        self.client = OpenAI(
            api_key=settings.XAI_API_KEY,
            base_url="https://api.x.ai/v1",
            timeout=120.0,
            max_retries=0,
        )

    def generate_response(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self.client.responses.create(
            model=self.model,
            input=[
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            store=False,
        )

        if not response.output_text:
            raise RuntimeError("Grok returned an empty response.")

        return response.output_text
