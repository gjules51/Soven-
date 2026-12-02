
"""
SOVEN OpenAI Embedding Provider
Generates semantic vectors using OpenAI's embeddings API.
"""

from openai import OpenAI

from soven.base_embedding_provider import BaseEmbeddingProvider
from soven.settings import settings


class OpenAIEmbeddingProvider(BaseEmbeddingProvider):
    def __init__(self, model="text-embedding-3-small"):
        if not settings.OPENAI_API_KEY:
            raise RuntimeError("OPENAI_API_KEY is missing.")

        self.model = model
        self.client = OpenAI(
            api_key=settings.OPENAI_API_KEY,
            timeout=30.0,
            max_retries=0
        )

    def embed(self, text: str) -> list[float]:
        if not text or not text.strip():
            raise ValueError("Text cannot be empty.")

        response = self.client.embeddings.create(
            model=self.model,
            input=text.strip(),
            encoding_format="float"
        )

        return response.data[0].embedding
