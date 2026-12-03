import sqlite3
from importlib import resources
from pathlib import Path

from faultgraph.domain.errors import MigrationError

_MIGRATIONS = resources.files("faultgraph.storage") / "migrations"


def connect(db_path: Path) -> sqlite3.Connection:
    """Open a connection with WAL, foreign keys and manual transaction control."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, isolation_level=None, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=5000")
    return conn


def available_migrations() -> list[tuple[int, str, str]]:
    """Return `(version, name, sql)` for every migration file, ordered by version."""
    found = []
    for entry in _MIGRATIONS.iterdir():
        if entry.name.endswith(".sql"):
            found.append((int(entry.name.split("_", 1)[0]), entry.name, entry.read_text("utf-8")))
    found.sort()
    versions = [version for version, _, _ in found]
    if versions != list(range(1, len(versions) + 1)):
        raise MigrationError(f"migration versions are not contiguous from 1: {versions}")
    return found


def schema_version(conn: sqlite3.Connection) -> int:
    return int(conn.execute("PRAGMA user_version").fetchone()[0])


def expected_version() -> int:
    return len(available_migrations())


def migrate(conn: sqlite3.Connection) -> int:
    """Apply pending migrations, one transaction each. Return the resulting version."""
    current = schema_version(conn)
    migrations = available_migrations()
    if current > len(migrations):
        raise MigrationError(f"database is at version {current}, newer than this code")
    for version, name, sql in migrations[current:]:
        # executescript commits any open transaction first, so BEGIN lives in the script.
        script = f"BEGIN IMMEDIATE;\n{sql}\nPRAGMA user_version = {version};\nCOMMIT;"
        try:
            conn.executescript(script)
        except sqlite3.Error as exc:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise MigrationError(f"migration {name} failed: {exc}") from exc
    return schema_version(conn)
