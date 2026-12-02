
from soven.memory_lifecycle import MemoryLifecycle


class FakeMemoryManager:
    def __init__(self):
        self.memories = {}
        self.next_id = 1

    def remember(self, content, category="general"):
        memory_id = self.next_id
        self.next_id += 1

        self.memories[memory_id] = {
            "id": memory_id,
            "category": category,
            "content": content,
            "updated_at": "2026-01-01T00:00:00+00:00",
        }

        return {"success": True, "memory_id": memory_id}

    def get_all_memories(self, limit=100):
        return list(self.memories.values())[:limit]

    def get_memory(self, memory_id):
        return self.memories.get(memory_id)

    def forget(self, memory_id):
        deleted = self.memories.pop(memory_id, None) is not None
        return {"success": deleted}


def test_review_detects_duplicates():
    manager = FakeMemoryManager()
    manager.remember("SOVEN coordinates AI models.")
    manager.remember("SOVEN coordinates AI models.")

    lifecycle = MemoryLifecycle(manager)
    report = lifecycle.review()

    assert len(report["potential_duplicates"]) == 1
    assert report["automatic_deletions"] == 0


def test_review_detects_old_memories():
    manager = FakeMemoryManager()
    manager.remember("An old project note.")

    lifecycle = MemoryLifecycle(manager)
    report = lifecycle.review()

    assert len(report["potentially_outdated"]) == 1


def test_review_does_not_delete_memories():
    manager = FakeMemoryManager()
    manager.remember("Keep this memory.")

    lifecycle = MemoryLifecycle(manager)
    lifecycle.review()

    assert len(manager.memories) == 1


def test_preview_existing_memory():
    manager = FakeMemoryManager()
    saved = manager.remember("SOVEN project mission.")

    lifecycle = MemoryLifecycle(manager)
    preview = lifecycle.preview_deletion(saved["memory_id"])

    assert preview["found"] is True
    assert preview["requires_approval"] is True


def test_preview_missing_memory():
    lifecycle = MemoryLifecycle(FakeMemoryManager())

    preview = lifecycle.preview_deletion(999)

    assert preview["found"] is False


def test_deletion_requires_approval():
    manager = FakeMemoryManager()
    saved = manager.remember("Protected memory.")

    lifecycle = MemoryLifecycle(manager)

    result = lifecycle.delete_approved(saved["memory_id"])

    assert result["success"] is False
    assert saved["memory_id"] in manager.memories


def test_approved_deletion():
    manager = FakeMemoryManager()
    saved = manager.remember("Memory to delete.")

    lifecycle = MemoryLifecycle(manager)

    result = lifecycle.delete_approved(
        saved["memory_id"],
        approved=True,
    )

    assert result["success"] is True
    assert saved["memory_id"] not in manager.memories
