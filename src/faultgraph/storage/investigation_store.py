"""SQL for Investigations as durable jobs.

Every state change is one short `BEGIN IMMEDIATE` transaction. A worker holds a lease
with a random token; every write it makes names that token, so a worker whose lease was
taken away cannot overwrite what happened after it.
"""

import json
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime

from pydantic import JsonValue

from faultgraph.domain.enums import InvestigationStatus
from faultgraph.domain.errors import ConflictError, QuotaExceededError, SaturatedError
from faultgraph.domain.models import StrictModel

EVENT_SCHEMA_VERSION = 1
MAX_EVENT_PAYLOAD_CHARS = 4000
GLOBAL_SCOPE = "global"
ROUTE = "POST /investigations"
_ACTIVE = ("queued", "running")


class InvestigationRow(StrictModel):
    investigation_id: str
    session_id: str
    scenario_run_id: str | None
    visible_until_ms: int | None
    index_version: str | None
    question: str
    status: InvestigationStatus
    attempts: int
    cancel_requested: bool
    result: dict[str, JsonValue] | None
    created_at_wall_ms: int
    started_at_wall_ms: int | None
    finished_at_wall_ms: int | None


class InvestigationEvent(StrictModel):
    seq: int
    event_type: str
    occurred_at: str
    payload: dict[str, JsonValue]


class Claim(StrictModel):
    investigation: InvestigationRow
    lease_token: str


class Limits(StrictModel):
    per_session_per_day: int
    global_per_day: int
    max_queued: int


@contextmanager
def _transaction(conn: sqlite3.Connection) -> Iterator[None]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def _iso(wall_ms: int) -> str:
    return datetime.fromtimestamp(wall_ms / 1000, UTC).isoformat(timespec="milliseconds")


def _day(wall_ms: int) -> str:
    return datetime.fromtimestamp(wall_ms / 1000, UTC).strftime("%Y-%m-%d")


def _row(row: sqlite3.Row) -> InvestigationRow:
    return InvestigationRow(
        investigation_id=row["id"],
        session_id=row["session_id"],
        scenario_run_id=row["scenario_run_id"],
        visible_until_ms=row["visible_until_ms"],
        index_version=row["index_version"],
        question=row["query"],
        status=InvestigationStatus(row["status"]),
        attempts=row["attempts"],
        cancel_requested=bool(row["cancel_requested"]),
        result=json.loads(row["result_json"]) if row["result_json"] else None,
        created_at_wall_ms=row["created_at_wall_ms"],
        started_at_wall_ms=row["started_at_wall_ms"],
        finished_at_wall_ms=row["finished_at_wall_ms"],
    )


def _append(
    conn: sqlite3.Connection,
    investigation_id: str,
    event_type: str,
    payload: dict[str, JsonValue],
    now_ms: int,
) -> int:
    """Append inside the caller's transaction. Sequences have no gaps."""
    seq = conn.execute(
        "SELECT COALESCE(MAX(seq), -1) + 1 FROM investigation_events WHERE investigation_id = ?",
        (investigation_id,),
    ).fetchone()[0]
    body = json.dumps(payload)
    if len(body) > MAX_EVENT_PAYLOAD_CHARS:
        body = json.dumps({"truncated": True, "stage": payload.get("stage")})
    conn.execute(
        "INSERT INTO investigation_events (investigation_id, seq, event_type, occurred_at,"
        " payload_json) VALUES (?, ?, ?, ?, ?)",
        (investigation_id, seq, event_type, _iso(now_ms), body),
    )
    return int(seq)


def _used(conn: sqlite3.Connection, scope: str, day: str) -> int:
    row = conn.execute(
        "SELECT reserved_count FROM quota_ledger WHERE scope = ? AND utc_day = ?", (scope, day)
    ).fetchone()
    return int(row[0]) if row else 0


def _reserve(conn: sqlite3.Connection, scope: str, day: str) -> None:
    conn.execute(
        "INSERT INTO quota_ledger (scope, utc_day, reserved_count) VALUES (?, ?, 1)"
        " ON CONFLICT (scope, utc_day) DO UPDATE SET reserved_count = reserved_count + 1",
        (scope, day),
    )


def quota_used(conn: sqlite3.Connection, session_id: str, now_ms: int) -> tuple[int, int]:
    day = _day(now_ms)
    return _used(conn, f"session:{session_id}", day), _used(conn, GLOBAL_SCOPE, day)


def create(
    conn: sqlite3.Connection,
    session_id: str,
    question: str,
    scenario_run_id: str | None,
    visible_until_ms: int | None,
    snapshot_revision: int | None,
    index_version: str | None,
    limits: Limits,
    now_ms: int,
    idempotency_key: str | None,
    body_hash: str,
) -> tuple[InvestigationRow, bool]:
    """Queue an Investigation and reserve its quota in one transaction.

    Returns the row and whether it was created now. A repeated idempotency key returns
    the first Investigation without reserving anything again.
    """
    day = _day(now_ms)
    with _transaction(conn):
        if idempotency_key is not None:
            seen = conn.execute(
                "SELECT body_hash, response_ref FROM idempotency_keys"
                " WHERE session_id = ? AND route = ? AND key = ?",
                (session_id, ROUTE, idempotency_key),
            ).fetchone()
            if seen is not None:
                if seen["body_hash"] != body_hash:
                    raise ConflictError("this idempotency key was used with a different request")
                existing = conn.execute(
                    "SELECT * FROM investigations WHERE id = ?", (seen["response_ref"],)
                ).fetchone()
                return _row(existing), False

        if _used(conn, f"session:{session_id}", day) >= limits.per_session_per_day:
            raise QuotaExceededError("daily investigation limit reached for this session")
        if _used(conn, GLOBAL_SCOPE, day) >= limits.global_per_day:
            raise QuotaExceededError("daily investigation limit reached for the demo")
        waiting = conn.execute(
            "SELECT COUNT(*) FROM investigations WHERE status IN ('queued', 'running')"
        ).fetchone()[0]
        if waiting >= limits.max_queued:
            raise SaturatedError("too many investigations are waiting; try again shortly")

        investigation_id = "inv_" + secrets.token_hex(12)
        conn.execute(
            "INSERT INTO investigations (id, session_id, scenario_run_id, snapshot_revision,"
            " visible_until_ms, index_version, query, status, created_at, created_at_wall_ms)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)",
            (
                investigation_id,
                session_id,
                scenario_run_id,
                snapshot_revision,
                visible_until_ms,
                index_version,
                question,
                _iso(now_ms),
                now_ms,
            ),
        )
        _append(conn, investigation_id, "investigation.queued", {}, now_ms)
        _reserve(conn, f"session:{session_id}", day)
        _reserve(conn, GLOBAL_SCOPE, day)
        if idempotency_key is not None:
            conn.execute(
                "INSERT INTO idempotency_keys (session_id, route, key, body_hash, response_ref,"
                " expires_at) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    session_id,
                    ROUTE,
                    idempotency_key,
                    body_hash,
                    investigation_id,
                    _iso(now_ms + 86_400_000),
                ),
            )
        row = conn.execute(
            "SELECT * FROM investigations WHERE id = ?", (investigation_id,)
        ).fetchone()
    return _row(row), True


def get(
    conn: sqlite3.Connection, session_id: str, investigation_id: str
) -> InvestigationRow | None:
    row = conn.execute(
        "SELECT * FROM investigations WHERE id = ? AND session_id = ?",
        (investigation_id, session_id),
    ).fetchone()
    return _row(row) if row else None


def list_for_session(
    conn: sqlite3.Connection, session_id: str, limit: int = 20
) -> list[InvestigationRow]:
    rows = conn.execute(
        "SELECT * FROM investigations WHERE session_id = ?"
        " ORDER BY created_at_wall_ms DESC, id LIMIT ?",
        (session_id, limit),
    ).fetchall()
    return [_row(row) for row in rows]


def has_active(conn: sqlite3.Connection, session_id: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM investigations"
        " WHERE session_id = ? AND status IN ('queued', 'running') LIMIT 1",
        (session_id,),
    ).fetchone()
    return row is not None


def clear_for_session(conn: sqlite3.Connection, session_id: str) -> int:
    """Delete the session's Investigations with their events and Evidence.

    The quota ledger is untouched: clearing does not give questions back. The caller owns
    the transaction and has checked that none is still queued or running.
    """
    deleted = conn.execute(
        "DELETE FROM investigations WHERE session_id = ?", (session_id,)
    ).rowcount
    conn.execute("DELETE FROM conversations WHERE session_id = ?", (session_id,))
    conn.execute("DELETE FROM idempotency_keys WHERE session_id = ?", (session_id,))
    return deleted


def list_events(
    conn: sqlite3.Connection, investigation_id: str, after_seq: int = -1, limit: int = 200
) -> list[InvestigationEvent]:
    rows = conn.execute(
        "SELECT seq, event_type, occurred_at, payload_json FROM investigation_events"
        " WHERE investigation_id = ? AND seq > ? ORDER BY seq LIMIT ?",
        (investigation_id, after_seq, limit),
    ).fetchall()
    return [
        InvestigationEvent(
            seq=row["seq"],
            event_type=row["event_type"],
            occurred_at=row["occurred_at"],
            payload=json.loads(row["payload_json"]),
        )
        for row in rows
    ]


def get_evidence(
    conn: sqlite3.Connection, session_id: str, investigation_id: str, evidence_id: str
) -> dict[str, JsonValue] | None:
    row = conn.execute(
        "SELECT e.content_json FROM evidence e JOIN investigations i ON i.id = e.investigation_id"
        " WHERE e.investigation_id = ? AND e.evidence_id = ? AND i.session_id = ?",
        (investigation_id, evidence_id, session_id),
    ).fetchone()
    if row is None:
        return None
    content: dict[str, JsonValue] = json.loads(row["content_json"])
    return content


# Worker side


def claim_next(
    conn: sqlite3.Connection, now_ms: int, lease_ms: int, max_running: int
) -> Claim | None:
    """Take the oldest queued Investigation, if a running slot is free."""
    with _transaction(conn):
        running = conn.execute(
            "SELECT COUNT(*) FROM investigations WHERE status = 'running'"
        ).fetchone()[0]
        if running >= max_running:
            return None
        row = conn.execute(
            "SELECT id FROM investigations WHERE status = 'queued'"
            " ORDER BY created_at_wall_ms, id LIMIT 1"
        ).fetchone()
        if row is None:
            return None
        token = secrets.token_hex(16)
        conn.execute(
            "UPDATE investigations SET status = 'running', lease_token = ?, lease_until_ms = ?,"
            " attempts = attempts + 1, started_at_wall_ms = ? WHERE id = ?",
            (token, now_ms + lease_ms, now_ms, row["id"]),
        )
        _append(conn, row["id"], "investigation.started", {}, now_ms)
        claimed = conn.execute("SELECT * FROM investigations WHERE id = ?", (row["id"],)).fetchone()
    return Claim(investigation=_row(claimed), lease_token=token)


def heartbeat(
    conn: sqlite3.Connection, investigation_id: str, token: str, now_ms: int, lease_ms: int
) -> tuple[bool, bool]:
    """Extend the lease. Returns `(still_ours, cancel_requested)`."""
    with _transaction(conn):
        cursor = conn.execute(
            "UPDATE investigations SET lease_until_ms = ?"
            " WHERE id = ? AND lease_token = ? AND status = 'running'",
            (now_ms + lease_ms, investigation_id, token),
        )
        if cursor.rowcount != 1:
            return False, False
        row = conn.execute(
            "SELECT cancel_requested FROM investigations WHERE id = ?", (investigation_id,)
        ).fetchone()
    return True, bool(row["cancel_requested"])


def append_event(
    conn: sqlite3.Connection,
    investigation_id: str,
    token: str,
    event_type: str,
    payload: dict[str, JsonValue],
    now_ms: int,
) -> bool:
    """Record progress, but only for the worker that still holds the lease."""
    with _transaction(conn):
        owner = conn.execute(
            "SELECT 1 FROM investigations WHERE id = ? AND lease_token = ? AND status = 'running'",
            (investigation_id, token),
        ).fetchone()
        if owner is None:
            return False
        _append(conn, investigation_id, event_type, payload, now_ms)
    return True


def finish(
    conn: sqlite3.Connection,
    investigation_id: str,
    token: str,
    status: InvestigationStatus,
    result: dict[str, JsonValue] | None,
    evidence: dict[str, dict[str, JsonValue]],
    tokens_used: int,
    now_ms: int,
    payload: dict[str, JsonValue] | None = None,
) -> bool:
    """Write the terminal state, its evidence and its event atomically, if still the owner."""
    event_type = {
        InvestigationStatus.FAILED: "investigation.failed",
        InvestigationStatus.CANCELLED: "investigation.cancelled",
    }.get(status, "investigation.completed")
    with _transaction(conn):
        row = conn.execute(
            "SELECT session_id, created_at_wall_ms FROM investigations"
            " WHERE id = ? AND lease_token = ? AND status = 'running'",
            (investigation_id, token),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "UPDATE investigations SET status = ?, result_json = ?, lease_token = NULL,"
            " lease_until_ms = NULL, finished_at_wall_ms = ? WHERE id = ?",
            (
                status.value,
                json.dumps(result) if result is not None else None,
                now_ms,
                investigation_id,
            ),
        )
        conn.executemany(
            "INSERT OR REPLACE INTO evidence (investigation_id, evidence_id, content_json)"
            " VALUES (?, ?, ?)",
            ((investigation_id, eid, json.dumps(content)) for eid, content in evidence.items()),
        )
        _append(
            conn, investigation_id, event_type, {"status": status.value, **(payload or {})}, now_ms
        )
        if tokens_used:
            day = _day(row["created_at_wall_ms"])
            conn.execute(
                "UPDATE quota_ledger SET tokens_used = tokens_used + ?"
                " WHERE utc_day = ? AND scope IN (?, ?)",
                (tokens_used, day, GLOBAL_SCOPE, f"session:{row['session_id']}"),
            )
    return True


def reap_expired(conn: sqlite3.Connection, now_ms: int) -> list[str]:
    """Fail every running Investigation whose lease ran out. Nothing is retried silently."""
    with _transaction(conn):
        rows = conn.execute(
            "SELECT id FROM investigations WHERE status = 'running' AND lease_until_ms < ?",
            (now_ms,),
        ).fetchall()
        for row in rows:
            conn.execute(
                "UPDATE investigations SET status = 'failed', lease_token = NULL,"
                " lease_until_ms = NULL, finished_at_wall_ms = ? WHERE id = ?",
                (now_ms, row["id"]),
            )
            _append(
                conn,
                row["id"],
                "investigation.failed",
                {"status": "failed", "reason": "the worker stopped responding", "retryable": True},
                now_ms,
            )
    return [row["id"] for row in rows]


def _cancel(conn: sqlite3.Connection, row: sqlite3.Row, reason: str, now_ms: int) -> None:
    if row["status"] == "queued":
        conn.execute(
            "UPDATE investigations SET status = 'cancelled', cancel_requested = 1,"
            " finished_at_wall_ms = ? WHERE id = ?",
            (now_ms, row["id"]),
        )
        _append(
            conn,
            row["id"],
            "investigation.cancelled",
            {"status": "cancelled", "reason": reason},
            now_ms,
        )
    elif row["status"] == "running":
        # The worker sees the flag at its next heartbeat and writes the terminal state.
        conn.execute("UPDATE investigations SET cancel_requested = 1 WHERE id = ?", (row["id"],))


def request_cancel(
    conn: sqlite3.Connection, session_id: str, investigation_id: str, now_ms: int
) -> InvestigationRow | None:
    """Idempotent: cancelling a finished Investigation changes nothing."""
    with _transaction(conn):
        row = conn.execute(
            "SELECT id, status FROM investigations WHERE id = ? AND session_id = ?",
            (investigation_id, session_id),
        ).fetchone()
        if row is None:
            return None
        _cancel(conn, row, "cancelled by the session", now_ms)
        after = conn.execute(
            "SELECT * FROM investigations WHERE id = ?", (investigation_id,)
        ).fetchone()
    return _row(after)


def cancel_for_scenario_run(conn: sqlite3.Connection, scenario_run_id: str, now_ms: int) -> int:
    """Cancel what is still in progress for a Scenario Run that was reset."""
    with _transaction(conn):
        rows = conn.execute(
            "SELECT id, status FROM investigations"
            " WHERE scenario_run_id = ? AND status IN ('queued', 'running')",
            (scenario_run_id,),
        ).fetchall()
        for row in rows:
            _cancel(conn, row, "the scenario run was reset", now_ms)
    return len(rows)


def worker_seen(conn: sqlite3.Connection, worker_id: str, now_ms: int) -> None:
    conn.execute(
        "INSERT INTO workers (id, last_seen_ms) VALUES (?, ?)"
        " ON CONFLICT (id) DO UPDATE SET last_seen_ms = excluded.last_seen_ms",
        (worker_id, now_ms),
    )
    conn.execute("DELETE FROM workers WHERE last_seen_ms < ?", (now_ms - 3_600_000,))


def worker_alive(conn: sqlite3.Connection, now_ms: int, within_ms: int = 30_000) -> bool:
    row = conn.execute(
        "SELECT 1 FROM workers WHERE last_seen_ms >= ? LIMIT 1", (now_ms - within_ms,)
    ).fetchone()
    return row is not None
