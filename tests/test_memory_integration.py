
"""
SOVEN Memory Integration Tests
Tests persistent storage and runtime memory retrieval.
"""

import tempfile
from pathlib import Path

from soven.memory_manager import MemoryManager
from soven.runtime import SovenRuntime


def test_memory_survives_restart():
    with tempfile.TemporaryDirectory() as temp_dir:
        database = Path(temp_dir) / "test_memory.db"

        # First memory manager saves information.
        first = MemoryManager(database_path=database)

        result = first.remember(
            "SOVEN is building a multi-model AI system.",
            category="project"
        )

        memory_id = result["memory_id"]

        # A new manager opens the same database.
        second = MemoryManager(database_path=database)

        recalled = second.get_memory(memory_id)

        assert recalled is not None
        assert recalled["content"] == (
            "SOVEN is building a multi-model AI system."
        )

        print("Persistent memory survived restart.")


def test_runtime_builds_memory_context():
    with tempfile.TemporaryDirectory() as temp_dir:
        database = Path(temp_dir) / "runtime_memory.db"

        runtime = SovenRuntime()
        runtime.memory = MemoryManager(database_path=database)

        runtime.memory.remember(
            "SOVEN uses OpenAI as its first real AI provider.",
            category="system"
        )

        context = runtime.memory.build_context("first real AI provider")

        assert "first real AI provider" in context

        print("Runtime memory retrieval successful.")


if __name__ == "__main__":
    test_memory_survives_restart()
    test_runtime_builds_memory_context()
    print("SOVEN MEMORY INTEGRATION PASSED")
