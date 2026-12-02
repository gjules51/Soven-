
"""
SOVEN Memory Manager

Coordinates persistent SQLite memory and semantic memory retrieval.
Provides safe storage, recall, deletion, and context construction.
"""

from soven.memory import SovenMemory
from soven.semantic_memory import SemanticMemory
from soven.logger import logger


class MemoryManager:
    def __init__(
        self,
        database_path=None,
        max_context_chars=6000,
        semantic_enabled=True
    ):
        if database_path is None:
            self.memory = SovenMemory()
        else:
            self.memory = SovenMemory(database_path=database_path)

        self.max_context_chars = max_context_chars
        self.semantic_enabled = semantic_enabled
        self.semantic_memory = None

        if self.semantic_enabled:
            try:
                self.semantic_memory = SemanticMemory(
                    database_path=self.memory.database_path
                )
                logger.info("Semantic memory initialized successfully.")
            except Exception:
                logger.exception(
                    "Semantic memory initialization failed. "
                    "Keyword memory remains available."
                )

    def remember(self, content, category="general", metadata=None):
        """Save a memory and index it semantically when available."""

        memory_id = self.memory.save(
            category=category,
            content=content,
            metadata=metadata
        )

        indexed = False
        indexing_error = None

        if self.semantic_memory:
            try:
                self.semantic_memory.index(memory_id, content)
                indexed = True
                logger.info("Memory %s indexed successfully.", memory_id)
            except Exception as error:
                indexing_error = str(error)
                logger.exception(
                    "Semantic indexing failed for memory %s.",
                    memory_id
                )

        result = {
            "success": True,
            "memory_id": memory_id,
            "category": category,
            "semantic_indexed": indexed,
            "message": "Memory saved successfully."
        }

        if indexing_error:
            result["semantic_warning"] = indexing_error

        return result

    def recall(self, query, limit=10):
        """Retrieve memories using keyword and semantic search."""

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
                    limit=limit
                )

                for item in semantic_results:
                    if item["id"] not in seen_ids:
                        item["retrieval_method"] = "semantic"
                        combined.append(item)
                        seen_ids.add(item["id"])

            except Exception:
                logger.exception(
                    "Semantic memory retrieval failed. "
                    "Keyword results will still be returned."
                )

        return combined[:limit]

    def get_memory(self, memory_id):
        """Retrieve a memory by its database ID."""
        return self.memory.get(memory_id)

    def get_all_memories(self, limit=100):
        """Return recently updated memories."""
        return self.memory.list_all(limit=limit)

    def forget(self, memory_id):
        """Delete a memory and its associated embedding."""

        existing = self.memory.get(memory_id)

        if existing is None:
            logger.warning("Memory %s was not found for deletion.", memory_id)
            return {
                "success": False,
                "memory_id": memory_id,
                "message": "Memory not found."
            }

        if self.semantic_memory:
            try:
                self.semantic_memory.delete(memory_id)
            except Exception:
                logger.exception(
                    "Semantic embedding deletion failed for memory %s.",
                    memory_id
                )
                return {
                    "success": False,
                    "memory_id": memory_id,
                    "message": (
                        "Memory was not deleted because its semantic "
                        "embedding could not be safely removed."
                    )
                }

        deleted = self.memory.delete(memory_id)

        if deleted:
            logger.info("Memory %s deleted successfully.", memory_id)

        return {
            "success": deleted,
            "memory_id": memory_id,
            "message": (
                "Memory and associated embedding deleted successfully."
                if deleted else "Memory deletion failed."
            )
        }

    def build_context(self, query, limit=10):
        """Build a bounded context string from relevant memories."""

        memories = self.recall(query, limit=limit)

        if not memories:
            return ""

        context_parts = [
            "RELEVANT SOVEN MEMORY:",
            "Use these stored facts when relevant to the current request."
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
