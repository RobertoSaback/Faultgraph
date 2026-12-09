"""Daily counters in `quota_ledger`, shared by every limit that must survive a restart.

A counter is read and incremented inside the caller's `BEGIN IMMEDIATE` transaction, so
two concurrent requests cannot both pass a check and both consume the last unit. Rows are
keyed by scope and UTC day. Deleting a session or its data never touches them: clearing
what a visitor stored does not give the visitor's quota back.
"""

import sqlite3
from datetime import UTC, datetime

# Scopes of limits that apply to the whole deployment, not to one session.
INVESTIGATIONS_GLOBAL = "global"
SESSIONS_GLOBAL = "sessions:global"
SCENARIO_RUNS_GLOBAL = "scenario_runs:global"

# Ledger rows older than this are deleted by housekeeping. Long enough to read back a
# month of daily usage; daily limits only ever look at the current day.
KEEP_DAYS = 31


def utc_day(wall_ms: int) -> str:
    return datetime.fromtimestamp(wall_ms / 1000, UTC).strftime("%Y-%m-%d")


def used(conn: sqlite3.Connection, scope: str, day: str) -> int:
    row = conn.execute(
        "SELECT reserved_count FROM quota_ledger WHERE scope = ? AND utc_day = ?", (scope, day)
    ).fetchone()
    return int(row[0]) if row else 0


def reserve(conn: sqlite3.Connection, scope: str, day: str) -> None:
    conn.execute(
        "INSERT INTO quota_ledger (scope, utc_day, reserved_count) VALUES (?, ?, 1)"
        " ON CONFLICT (scope, utc_day) DO UPDATE SET reserved_count = reserved_count + 1",
        (scope, day),
    )


def prune(conn: sqlite3.Connection, now_ms: int) -> int:
    """Delete counters of days that no limit reads any more. The caller owns the transaction."""
    cutoff = utc_day(now_ms - KEEP_DAYS * 86_400_000)
    return conn.execute("DELETE FROM quota_ledger WHERE utc_day < ?", (cutoff,)).rowcount
