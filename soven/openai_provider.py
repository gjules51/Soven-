
"""
SOVEN OpenAI Provider

Real AI integration using the OpenAI Responses API.
"""

from openai import OpenAI
from soven.base_provider import BaseProvider
from soven.settings import settings


class OpenAIProvider(BaseProvider):

    def __init__(
        self,
        model: str = "gpt-6-luna",
        max_output_tokens: int = 300,
    ):
        super().__init__(
            provider_name="openai",
            model=model,
            capabilities=[
                "text",
                "reasoning",
                "coding",
                "research",
            ],
        )

        self.max_output_tokens = max_output_tokens

        if not settings.OPENAI_API_KEY:
            raise RuntimeError(
                "OPENAI_API_KEY is missing. "
                "Check the project root .env file."
            )

        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            timeout=30.0,
            max_retries=0,
        )

    def generate_response(self, prompt: str) -> str:

        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty.")

        response = self.client.responses.create(
            model=self.model,
            input=prompt,
            max_output_tokens=self.max_output_tokens,
        )

        return response.output_text
