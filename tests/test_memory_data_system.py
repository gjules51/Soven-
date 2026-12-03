import os

import pytest

from pathlib import Path
from tempfile import TemporaryDirectory

from soven.memory_manager import MemoryManager
from soven.data_backup import MemoryBackup
from soven.data_integrity import DataIntegrity


@pytest.mark.skipif(
    not os.getenv("OPENAI_API_KEY"),
    reason="Needs a real OpenAI key for embeddings.",
)
def test_complete_memory_data_system():
    with TemporaryDirectory() as folder:
        root = Path(folder)
        database = root / "soven_test.db"
        restored = root / "restored_test.db"

        # Initialize unified memory
        memory = MemoryManager(
            database_path=database,
            semantic_enabled=True
        )

        # Save a memory
        saved = memory.remember(
            "SOVEN coordinates AI models, agents, and tools.",
            category="system_identity"
        )

        assert saved["success"] is True

        # Verify keyword and semantic retrieval
        results = memory.recall(
            "What does SOVEN coordinate?"
        )

        assert len(results) > 0
        assert any(
            item["content"].startswith("SOVEN coordinates")
            for item in results
        )

        # Check database integrity
        integrity = DataIntegrity(database).run_check()

        assert integrity["healthy"] is True
        assert "memories" in integrity["tables"]
        assert integrity["tables"]["memories"] == 1

        # Back up the database
        backup_manager = MemoryBackup(database)
        backup = backup_manager.create_backup()

        assert backup["success"] is True

        # Restore the backup
        restoration = backup_manager.restore_backup(
            backup["backup_path"],
            restored
        )

        assert restoration["success"] is True

        # Reopen restored database and verify memory survives
        restored_memory = MemoryManager(
            database_path=restored,
            semantic_enabled=True
        )

        recovered = restored_memory.get_memory(
            saved["memory_id"]
        )

        assert recovered is not None
        assert recovered["content"] == (
            "SOVEN coordinates AI models, agents, and tools."
        )

        print("Unified memory verified.")
        print("Semantic retrieval verified.")
        print("Database integrity verified.")
        print("Backup and restoration verified.")
        print("Memory survived restoration.")


if __name__ == "__main__":
    test_complete_memory_data_system()
