
"""SOVEN database backup and recovery."""

import sqlite3
from pathlib import Path
from datetime import datetime, timezone


class MemoryBackup:
    def __init__(self, database_path, backup_directory=None):
        self.database_path = Path(database_path)

        if backup_directory is None:
            backup_directory = (
                self.database_path.parent / "backups"
            )

        self.backup_directory = Path(backup_directory)
        self.backup_directory.mkdir(parents=True, exist_ok=True)

    def create_backup(self):
        if not self.database_path.exists():
            raise FileNotFoundError(
                f"Database not found: {self.database_path}"
            )

        timestamp = datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S_%f"
        )

        backup_path = (
            self.backup_directory
            / f"soven_memory_{timestamp}.db"
        )

        source = sqlite3.connect(str(self.database_path))
        destination = sqlite3.connect(str(backup_path))

        try:
            source.backup(destination)
            result = destination.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            if not result or result[0] != "ok":
                raise RuntimeError(
                    f"Backup integrity check failed: {result}"
                )

        except Exception:
            destination.close()
            source.close()

            if backup_path.exists():
                backup_path.unlink()

            raise

        destination.close()
        source.close()

        return {
            "success": True,
            "backup_path": str(backup_path),
            "message": "Database backup created and verified."
        }

    def list_backups(self):
        backups = sorted(
            self.backup_directory.glob("soven_memory_*.db"),
            key=lambda path: path.stat().st_mtime,
            reverse=True
        )

        return [
            {
                "path": str(path),
                "size_bytes": path.stat().st_size
            }
            for path in backups
        ]

    def verify_backup(self, backup_path):
        backup_path = Path(backup_path)

        if not backup_path.is_file():
            raise FileNotFoundError(
                f"Backup not found: {backup_path}"
            )

        connection = sqlite3.connect(str(backup_path))

        try:
            result = connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            return {
                "valid": bool(result and result[0] == "ok"),
                "result": result[0] if result else "No result"
            }
        finally:
            connection.close()

    def restore_backup(self, backup_path, destination_path):
        backup_path = Path(backup_path)
        destination_path = Path(destination_path)

        if not backup_path.is_file():
            raise FileNotFoundError(
                f"Backup not found: {backup_path}"
            )

        if backup_path.resolve() == destination_path.resolve():
            raise ValueError(
                "Backup and destination must be different files."
            )

        verification = self.verify_backup(backup_path)

        if not verification["valid"]:
            raise RuntimeError(
                "Cannot restore an invalid backup."
            )

        destination_path.parent.mkdir(
            parents=True,
            exist_ok=True
        )

        source = sqlite3.connect(str(backup_path))
        destination = sqlite3.connect(str(destination_path))

        try:
            source.backup(destination)

            result = destination.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            if not result or result[0] != "ok":
                raise RuntimeError(
                    "Restored database failed integrity check."
                )
        finally:
            destination.close()
            source.close()

        return {
            "success": True,
            "destination": str(destination_path),
            "message": "Database restored and verified."
        }
