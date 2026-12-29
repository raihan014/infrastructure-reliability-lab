"""SQLite initialization and read-only application access."""

import argparse
import os
import sqlite3
from contextlib import closing
from pathlib import Path

DEFAULT_DB_PATH = "/var/lib/lab/lab.db"


def configured_db_path() -> str:
    return os.environ.get("LAB_DB_PATH", DEFAULT_DB_PATH)


def connect_existing_database(db_path: str) -> sqlite3.Connection:
    uri = f"{Path(db_path).resolve().as_uri()}?mode=rw"
    return sqlite3.connect(uri, uri=True, timeout=5.0)


def check_database_ready(db_path: str) -> None:
    with closing(connect_existing_database(db_path)) as connection:
        row = connection.execute(
            "SELECT version FROM schema_version WHERE version = 1"
        ).fetchone()
        if row is None:
            raise sqlite3.DatabaseError("Expected schema version row is missing")


def initialize_database(db_path: str) -> None:
    database_path = Path(db_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)

    with closing(sqlite3.connect(database_path, timeout=5.0)) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_version (
                version INTEGER PRIMARY KEY CHECK (version > 0)
            )
            """
        )
        connection.execute(
            "INSERT OR IGNORE INTO schema_version (version) VALUES (1)"
        )
        connection.commit()


def init_db_cli() -> None:
    parser = argparse.ArgumentParser(
        description="Initialize the lab SQLite database."
    )
    parser.add_argument(
        "--db-path",
        default=configured_db_path(),
        help="Database file path (defaults to LAB_DB_PATH or the documented VM path).",
    )
    arguments = parser.parse_args()
    initialize_database(arguments.db_path)
    print(f"Initialized database: {Path(arguments.db_path).resolve()}")
