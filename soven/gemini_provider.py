from google import genai

from soven.base_provider import BaseProvider
from soven.settings import settings


class GeminiProvider(BaseProvider):

    def __init__(self, model="gemini-3.8-flash"):
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("Gemini API key is missing")

        super().__init__(
            provider_name="google",
            model=model,
            capabilities=[
                "text",
                "reasoning",
                "coding",
                "research",
            ],
        )

        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY
        )

    def generate_response(self, prompt: str) -> str:
        if not prompt or not prompt.strip():
            raise ValueError("Prompt cannot be empty")

        response = self.client.models.generate_content(
            model=self.model,
            contents=prompt,
        )

        if not response.text:
            raise RuntimeError("Gemini returned an empty response")

        return response.text