import os

import pytest

from soven.openai_embedding_provider import OpenAIEmbeddingProvider


@pytest.mark.skipif(
    not os.getenv("OPENAI_API_KEY"),
    reason="Needs a real OpenAI key for embeddings.",
)
def test_openai_embedding_generation():
    provider = OpenAIEmbeddingProvider()

    vector = provider.embed(
        "SOVEN is a personal multi-model AI system."
    )

    assert isinstance(vector, list)
    assert len(vector) == 1536
    assert all(isinstance(value, float) for value in vector)

    print("Embedding generated successfully.")
    print("Vector dimensions:", len(vector))


if __name__ == "__main__":
    test_openai_embedding_generation()
