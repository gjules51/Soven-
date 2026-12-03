
"""
SOVEN Memory Manager
Coordinates persistent storage, semantic retrieval,
security validation, and memory lifecycle operations.
"""

from soven.memory import SovenMemory
from soven.memory_security import MemorySecurity
from soven.semantic_memory import SemanticMemory
from soven.settings import settings


class MemoryManager:
    def __init__(
        self,
        database_path=None,
        max_context_chars=6000,
        semantic_enabled=None,
    ):
        if database_path is None:
            self.memory = SovenMemory()
        else:
            self.memory = SovenMemory(database_path=database_path)

        self.max_context_chars = max_context_chars
        self.security = MemorySecurity()

        # Semantic search uses OpenAI embeddings; on by default only
        # when an OpenAI key is configured.
        if semantic_enabled is None:
            semantic_enabled = bool(settings.OPENAI_API_KEY)

        self.semantic_enabled = semantic_enabled
        self.semantic_memory = None

        if self.semantic_enabled:
            self.semantic_memory = SemanticMemory(
                database_path=self.memory.database_path
            )

    def remember(self, content, category="general", metadata=None):
        # Security validation happens before persistent storage.
        self.security.validate(content)

        memory_id = self.memory.save(
            category=category,
            content=content,
            metadata=metadata,
        )

        indexed = False
        indexing_error = None

        if self.semantic_memory:
            try:
                self.semantic_memory.index(memory_id, content)
                indexed = True
            except Exception as error:
                indexing_error = str(error)

        result = {
            "success": True,
            "memory_id": memory_id,
            "category": category,
            "semantic_indexed": indexed,
            "message": "Memory saved successfully.",
        }

        if indexing_error:
            result["semantic_warning"] = indexing_error

        return result

    def recall(self, query, limit=10):
        keyword_results = self.memory.search(query, limit=limit)

        combined = []
        seen_ids = set()

        for item in keyword_results:
            item["retrieval_method"] = "keyword"
            combined.append(item)
            seen_ids.add(item["id"])

        if self.semantic_memory:
            try:
                semantic_results = self.semantic_memory.search(
                    query,
                    limit=limit,
                )

                for item in semantic_results:
                    if item["id"] not in seen_ids:
                        item["retrieval_method"] = "semantic"
                        combined.append(item)
                        seen_ids.add(item["id"])

            except Exception:
                # Keyword retrieval remains available if semantic
                # retrieval temporarily fails.
                pass

        combined.sort(
            key=lambda item: item.get("similarity", 1.0),
            reverse=True,
        )

        return combined[:limit]

    def get_memory(self, memory_id):
        return self.memory.get(memory_id)

    def get_all_memories(self, limit=100):
        return self.memory.list_all(limit=limit)

    def forget(self, memory_id):
        existing = self.memory.get(memory_id)

        if existing is None:
            return {
                "success": False,
                "memory_id": memory_id,
                "message": "Memory not found.",
            }

        if self.semantic_memory:
            self.semantic_memory.delete(memory_id)

        deleted = self.memory.delete(memory_id)

        return {
            "success": deleted,
            "memory_id": memory_id,
            "message": (
                "Memory and associated embedding deleted successfully."
                if deleted
                else "Memory deletion failed."
            ),
        }

    def build_context(self, query, limit=10):
        memories = self.recall(query, limit=limit)

        if not memories:
            return ""

        context_parts = [
            "RELEVANT SOVEN MEMORY:",
            "Use these stored facts when relevant to the current request.",
        ]

        current_length = sum(len(part) for part in context_parts)

        for memory in memories:
            entry = (
                f"\n[{memory['category']}] "
                f"{memory['content']}"
            )

            if current_length + len(entry) > self.max_context_chars:
                break

            context_parts.append(entry)
            current_length += len(entry)

        return "\n".join(context_parts)
