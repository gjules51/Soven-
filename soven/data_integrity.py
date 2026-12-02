
"""SOVEN database integrity and health diagnostics."""

import sqlite3
from pathlib import Path
from datetime import datetime, timezone


class DataIntegrity:
    def __init__(self, database_path):
        self.database_path = Path(database_path)

    def run_check(self):
        report = {
            "checked_at": datetime.now(timezone.utc).isoformat(),
            "database": str(self.database_path),
            "exists": self.database_path.is_file(),
            "readable": False,
            "integrity": None,
            "foreign_key_violations": [],
            "tables": {},
            "healthy": False,
            "errors": [],
        }

        if not report["exists"]:
            report["errors"].append("Database file does not exist.")
            return report

        try:
            connection = sqlite3.connect(
                str(self.database_path)
            )
            connection.row_factory = sqlite3.Row

            report["readable"] = True

            integrity = connection.execute(
                "PRAGMA integrity_check"
            ).fetchone()

            report["integrity"] = (
                integrity[0] if integrity else "No result"
            )

            violations = connection.execute(
                "PRAGMA foreign_key_check"
            ).fetchall()

            report["foreign_key_violations"] = [
                dict(row) for row in violations
            ]

            tables = connection.execute("""
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                AND name NOT LIKE 'sqlite_%'
                ORDER BY name
            """).fetchall()

            for table in tables:
                table_name = table["name"]

                # Table names originate from SQLite's own schema.
                safe_name = '"' + table_name.replace('"', '""') + '"'

                count = connection.execute(
                    f"SELECT COUNT(*) FROM {safe_name}"
                ).fetchone()[0]

                report["tables"][table_name] = count

            connection.close()

        except sqlite3.Error as error:
            report["errors"].append(str(error))

        report["healthy"] = (
            report["readable"]
            and report["integrity"] == "ok"
            and not report["foreign_key_violations"]
            and not report["errors"]
        )

        return report
