
"""
SOVEN Memory Lifecycle
Reviews memories for duplicates and potential cleanup.
Never deletes memories automatically.
"""

from datetime import datetime, timezone


class MemoryLifecycle:

    def __init__(self, memory_manager):
        self.memory_manager = memory_manager

    def review(self, limit=500):
        """Generate a cleanup report without modifying memories."""

        memories = self.memory_manager.get_all_memories(limit=limit)

        duplicate_groups = {}
        old_memories = []

        now = datetime.now(timezone.utc)

        for memory in memories:
            content = memory.get("content", "").strip().lower()

            if content:
                duplicate_groups.setdefault(content, []).append(memory)

            timestamp = memory.get("updated_at")

            if timestamp:
                try:
                    updated = datetime.fromisoformat(
                        timestamp.replace("Z", "+00:00")
                    )

                    if updated.tzinfo is None:
                        updated = updated.replace(tzinfo=timezone.utc)

                    age_days = (now - updated).days

                    if age_days >= 180:
                        old_memories.append({
                            "id": memory["id"],
                            "category": memory["category"],
                            "content": memory["content"],
                            "age_days": age_days,
                            "recommendation": "Review for relevance",
                        })

                except (ValueError, TypeError):
                    continue

        duplicates = []

        for entries in duplicate_groups.values():
            if len(entries) > 1:
                duplicates.append({
                    "memory_ids": [item["id"] for item in entries],
                    "content": entries[0]["content"],
                    "count": len(entries),
                    "recommendation": "Review possible duplicates",
                })

        return {
            "total_reviewed": len(memories),
            "potential_duplicates": duplicates,
            "potentially_outdated": old_memories,
            "automatic_deletions": 0,
        }

    def preview_deletion(self, memory_id):
        """Show a memory before the user decides to delete it."""

        memory = self.memory_manager.get_memory(memory_id)

        if memory is None:
            return {
                "found": False,
                "memory_id": memory_id,
            }

        return {
            "found": True,
            "memory_id": memory_id,
            "category": memory["category"],
            "content": memory["content"],
            "requires_approval": True,
        }

    def delete_approved(self, memory_id, approved=False):
        """Delete only after explicit approval."""

        if not approved:
            return {
                "success": False,
                "message": "Explicit approval is required.",
            }

        return self.memory_manager.forget(memory_id)
