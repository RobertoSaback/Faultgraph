import sqlite3
from pathlib import Path

import pytest

from faultgraph.storage import db


def test_migrate_reaches_the_expected_version_and_is_idempotent(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "nested" / "fg.sqlite3")
    assert db.schema_version(conn) == 0
    assert db.migrate(conn) == db.expected_version() >= 1
    assert db.migrate(conn) == db.expected_version()
    conn.close()


def test_connection_uses_wal_and_foreign_keys(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "fg.sqlite3")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    conn.close()


def test_foreign_keys_and_status_checks_are_enforced(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "fg.sqlite3")
    db.migrate(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO conversations (id, session_id, created_at) VALUES ('c1', 'missing', 'now')"
        )
    conn.execute("INSERT INTO sessions (id, created_at, expires_at) VALUES ('s1', 'now', 'later')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO investigations (id, session_id, query, status, created_at)"
            " VALUES ('i1', 's1', 'why?', 'thinking', 'now')"
        )
    conn.close()


def test_answer_keys_are_stored_apart_from_scenario_runs(tmp_path: Path) -> None:
    conn = db.connect(tmp_path / "fg.sqlite3")
    db.migrate(conn)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(scenario_runs)")}
    assert not {c for c in columns if "answer" in c or "private" in c}
    conn.close()
