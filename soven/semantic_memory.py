
"""
SOVEN Semantic Memory
Stores embeddings linked to primary memories and retrieves by meaning.
"""

import json
import math
import sqlite3

from soven.memory import DATABASE_PATH
from soven.openai_embedding_provider import OpenAIEmbeddingProvider


class SemanticMemory:
    def __init__(
        self,
        embedding_provider=None,
        database_path=DATABASE_PATH
    ):
        self.database_path = database_path
        self.embedding_provider = (
            embedding_provider or OpenAIEmbeddingProvider()
        )
        self.initialize_database()

    def _connect(self):
        connection = sqlite3.connect(self.database_path)
        connection.row_factory = sqlite3.Row
        return connection

    def initialize_database(self):
        with self._connect() as connection:
            connection.execute("PRAGMA foreign_keys = ON")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS memory_embeddings (
                    memory_id INTEGER PRIMARY KEY,
                    embedding TEXT NOT NULL,
                    created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (memory_id)
                        REFERENCES memories(id)
                        ON DELETE CASCADE
                )
            """)

    def index(self, memory_id, content):
        """Create or update an embedding for an existing memory."""

        if not content or not content.strip():
            raise ValueError("Memory content cannot be empty.")

        vector = self.embedding_provider.embed(content)

        with self._connect() as connection:
            connection.execute(
                "PRAGMA foreign_keys = ON"
            )
            connection.execute("""
                INSERT INTO memory_embeddings (memory_id, embedding)
                VALUES (?, ?)
                ON CONFLICT(memory_id)
                DO UPDATE SET
                    embedding = excluded.embedding,
                    created_at = CURRENT_TIMESTAMP
            """, (memory_id, json.dumps(vector)))

        return memory_id

    @staticmethod
    def cosine_similarity(vector_a, vector_b):
        if len(vector_a) != len(vector_b):
            raise ValueError("Embedding dimensions do not match.")

        dot_product = sum(
            a * b for a, b in zip(vector_a, vector_b)
        )
        magnitude_a = math.sqrt(sum(a * a for a in vector_a))
        magnitude_b = math.sqrt(sum(b * b for b in vector_b))

        if magnitude_a == 0 or magnitude_b == 0:
            return 0.0

        return dot_product / (magnitude_a * magnitude_b)

    def search(self, query, limit=10, minimum_score=0.0):
        """Find existing memories by semantic similarity."""

        if not query or not query.strip():
            return []

        query_vector = self.embedding_provider.embed(query)

        with self._connect() as connection:
            rows = connection.execute("""
                SELECT
                    memories.*,
                    memory_embeddings.embedding
                FROM memories
                INNER JOIN memory_embeddings
                    ON memories.id = memory_embeddings.memory_id
            """).fetchall()

        results = []

        for row in rows:
            stored_vector = json.loads(row["embedding"])

            score = self.cosine_similarity(
                query_vector,
                stored_vector
            )

            if score >= minimum_score:
                memory = dict(row)
                memory.pop("embedding", None)
                memory["metadata"] = json.loads(
                    memory["metadata"]
                )
                memory["similarity"] = score
                results.append(memory)

        results.sort(
            key=lambda item: item["similarity"],
            reverse=True
        )

        return results[:limit]

    def delete(self, memory_id):
        """Delete an embedding associated with a memory."""

        with self._connect() as connection:
            cursor = connection.execute("""
                DELETE FROM memory_embeddings
                WHERE memory_id = ?
            """, (memory_id,))

            return cursor.rowcount > 0
