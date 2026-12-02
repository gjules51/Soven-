
import sqlite3
from pathlib import Path

from soven.data_backup import MemoryBackup


def test_memory_backup_and_restore(tmp_path):
    # Create a temporary source database
    database = tmp_path / "test_memory.db"

    connection = sqlite3.connect(database)
    connection.execute("""
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY,
            content TEXT NOT NULL
        )
    """)
    connection.execute(
        "INSERT INTO memories (content) VALUES (?)",
        ("SOVEN backup verification test",)
    )
    connection.commit()
    connection.close()

    # Create and verify backup
    manager = MemoryBackup(database)
    result = manager.create_backup()

    assert result["success"] is True

    backup_path = Path(result["backup_path"])
    assert backup_path.exists()

    verification = manager.verify_backup(backup_path)
    assert verification["valid"] is True

    # Verify backup listing
    backups = manager.list_backups()
    assert len(backups) == 1
    assert backups[0]["path"] == str(backup_path)

    # Restore into a separate database
    restored_database = tmp_path / "restored_memory.db"

    restored = manager.restore_backup(
        backup_path,
        restored_database
    )

    assert restored["success"] is True
    assert restored_database.exists()

    # Verify restored data
    connection = sqlite3.connect(restored_database)
    row = connection.execute(
        "SELECT content FROM memories WHERE id = 1"
    ).fetchone()
    connection.close()

    assert row[0] == "SOVEN backup verification test"

    print("Backup created successfully.")
    print("Backup integrity verified.")
    print("Backup listing verified.")
    print("Database restoration verified.")
