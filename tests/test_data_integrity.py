
import sqlite3

from soven.data_integrity import DataIntegrity


def test_database_integrity_check(tmp_path):
    database = tmp_path / "integrity_test.db"

    connection = sqlite3.connect(database)

    connection.execute("""
        CREATE TABLE memories (
            id INTEGER PRIMARY KEY,
            content TEXT NOT NULL
        )
    """)

    connection.execute(
        "INSERT INTO memories (content) VALUES (?)",
        ("SOVEN integrity test",)
    )

    connection.commit()
    connection.close()

    checker = DataIntegrity(database)
    report = checker.run_check()

    assert report["exists"] is True
    assert report["readable"] is True
    assert report["integrity"] == "ok"
    assert report["healthy"] is True
    assert report["tables"]["memories"] == 1
    assert report["errors"] == []

    print("Database integrity verified.")
    print("Tables:", report["tables"])
    print("Healthy:", report["healthy"])


def test_missing_database_is_reported(tmp_path):
    database = tmp_path / "missing.db"

    checker = DataIntegrity(database)
    report = checker.run_check()

    assert report["exists"] is False
    assert report["healthy"] is False
    assert report["errors"]
