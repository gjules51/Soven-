
import sqlite3

from soven.memory_manager import MemoryManager
from soven.memory_lifecycle import MemoryLifecycle
from soven.data_backup import MemoryBackup
from soven.memory_security import MemorySecurityError


def test_memory_foundation_end_to_end(tmp_path):
    database = tmp_path / "soven_test.db"
    backup_directory = tmp_path / "backups"

    # 1. Save a memory without making semantic API calls.
    memory = MemoryManager(
        database_path=database,
        semantic_enabled=False,
    )

    result = memory.remember(
        "SOVEN is my personal AI command system.",
        category="project",
    )

    assert result["success"] is True
    memory_id = result["memory_id"]

    # 2. Restart the manager and verify persistence.
    restarted_memory = MemoryManager(
        database_path=database,
        semantic_enabled=False,
    )

    saved = restarted_memory.get_memory(memory_id)

    assert saved is not None
    assert saved["content"] == "SOVEN is my personal AI command system."

    # 3. Verify deletion requires approval.
    lifecycle = MemoryLifecycle(restarted_memory)

    preview = lifecycle.preview_deletion(memory_id)
    assert preview["requires_approval"] is True

    denied = lifecycle.delete_approved(
        memory_id,
        approved=False,
    )
    assert denied["success"] is False

    assert restarted_memory.get_memory(memory_id) is not None

    # 4. Create and verify a database backup.
    backup = MemoryBackup(
        database_path=database,
        backup_directory=backup_directory,
    )

    backup_result = backup.create_backup()

    assert backup_result["success"] is True

    backup_path = backup_result["backup_path"]

    assert backup.verify_backup(backup_path)["valid"] is True

    # 5. Restore the backup into a separate database.
    restored_database = tmp_path / "restored.db"

    restore_result = backup.restore_backup(
        backup_path,
        restored_database,
    )

    assert restore_result["success"] is True

    connection = sqlite3.connect(str(restored_database))

    try:
        row = connection.execute(
            "SELECT content FROM memories WHERE id = ?",
            (memory_id,),
        ).fetchone()
    finally:
        connection.close()

    assert row is not None
    assert row[0] == "SOVEN is my personal AI command system."

    # 6. Confirm memory security rejects a password.
    try:
        restarted_memory.remember(
            "password=example-secret-value",
            category="test",
        )
    except MemorySecurityError:
        pass
    else:
        raise AssertionError(
            "Memory security failed to reject a secret."
        )
