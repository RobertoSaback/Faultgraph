"""SQL for sessions and Scenario Runs. Every read of a run is scoped to its session."""

import json
import sqlite3
from datetime import UTC, datetime

from faultgraph.domain.errors import QuotaExceededError
from faultgraph.domain.models import StrictModel
from faultgraph.scenarios.clock import ClockState
from faultgraph.scenarios.engine import METRIC_PERIOD_S, MetricPoint, ObservableEvent
from faultgraph.storage import quota


class SessionRow(StrictModel):
    session_id: str
    created_at_ms: int
    expires_at_ms: int


class RunLimits(StrictModel):
    """Checked in the transaction that stores the run, so concurrent requests cannot both pass."""

    per_session_per_day: int
    global_per_day: int


class ScenarioRunRow(StrictModel):
    scenario_run_id: str
    session_id: str
    status: str  # "active" or "cancelled"; running, paused and finished come from the clock
    preset_id: str | None
    preset_version: int | None
    public_config: dict[str, object] | None
    unavailable: dict[str, object]
    clock: ClockState
    revision: int
    created_at_wall_ms: int
    data_mode: str = "simulated"
    replay_id: str | None = None
    metric_period_s: int = METRIC_PERIOD_S


_DAY_MS = 24 * 60 * 60 * 1000
# Housekeeping deletes at most this many expired sessions per pass, so one pass holds the
# write lock briefly even when each session owns large Scenario Runs.
PURGE_BATCH = 20


def _iso(wall_ms: int) -> str:
    return datetime.fromtimestamp(wall_ms / 1000, UTC).isoformat(timespec="milliseconds")


def create_session(
    conn: sqlite3.Connection,
    session_id: str,
    now_ms: int,
    ttl_s: int,
    global_per_day: int | None = None,
) -> None:
    """Store a session. With `global_per_day`, refuse once that many were created today."""
    day = quota.utc_day(now_ms)
    conn.execute("BEGIN IMMEDIATE")
    try:
        if global_per_day is not None:
            if quota.used(conn, quota.SESSIONS_GLOBAL, day) >= global_per_day:
                raise QuotaExceededError("the demo has started as many sessions as it can today")
            quota.reserve(conn, quota.SESSIONS_GLOBAL, day)
        conn.execute(
            "INSERT INTO sessions (id, created_at, expires_at) VALUES (?, ?, ?)",
            (session_id, _iso(now_ms), _iso(now_ms + ttl_s * 1000)),
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def get_session(conn: sqlite3.Connection, session_id: str, now_ms: int) -> SessionRow | None:
    row = conn.execute(
        "SELECT id, created_at, expires_at FROM sessions WHERE id = ?", (session_id,)
    ).fetchone()
    if row is None:
        return None
    expires = int(datetime.fromisoformat(row["expires_at"]).timestamp() * 1000)
    if expires <= now_ms:
        return None
    created = int(datetime.fromisoformat(row["created_at"]).timestamp() * 1000)
    return SessionRow(session_id=row["id"], created_at_ms=created, expires_at_ms=expires)


def count_runs_since(conn: sqlite3.Connection, session_id: str, since_wall_ms: int) -> int:
    """Runs created since then, including the ones the visitor cleared afterwards."""
    args = (session_id, since_wall_ms)
    kept = conn.execute(
        "SELECT COUNT(*) FROM scenario_runs WHERE session_id = ? AND created_at_wall_ms >= ?",
        args,
    ).fetchone()
    cleared = conn.execute(
        "SELECT COUNT(*) FROM cleared_scenario_runs"
        " WHERE session_id = ? AND created_at_wall_ms >= ?",
        args,
    ).fetchone()
    return int(kept[0]) + int(cleared[0])


def clear_runs(conn: sqlite3.Connection, session_id: str) -> int:
    """Delete every run of the session with its telemetry. The caller owns the transaction."""
    conn.execute(
        "INSERT INTO cleared_scenario_runs (session_id, created_at_wall_ms)"
        " SELECT session_id, created_at_wall_ms FROM scenario_runs WHERE session_id = ?",
        (session_id,),
    )
    return conn.execute("DELETE FROM scenario_runs WHERE session_id = ?", (session_id,)).rowcount


def _consume_run_quota(
    conn: sqlite3.Connection, session_id: str, now_ms: int, limits: RunLimits
) -> None:
    if count_runs_since(conn, session_id, now_ms - _DAY_MS) >= limits.per_session_per_day:
        raise QuotaExceededError("daily scenario run limit reached for this session")
    day = quota.utc_day(now_ms)
    if quota.used(conn, quota.SCENARIO_RUNS_GLOBAL, day) >= limits.global_per_day:
        raise QuotaExceededError("the demo has started as many scenario runs as it can today")
    quota.reserve(conn, quota.SCENARIO_RUNS_GLOBAL, day)


def insert_run(
    conn: sqlite3.Connection,
    run: ScenarioRunRow,
    seed: int,
    engine_version: str,
    private_config: dict[str, object],
    answer_key: dict[str, object],
    events: tuple[ObservableEvent, ...],
    metrics: tuple[MetricPoint, ...],
    limits: RunLimits | None = None,
) -> None:
    """Persist a run and all of its telemetry in one transaction.

    With `limits`, the session's and the deployment's daily run limits are checked and
    consumed in that same transaction.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        if limits is not None:
            _consume_run_quota(conn, run.session_id, run.created_at_wall_ms, limits)
        conn.execute(
            "INSERT INTO scenario_runs (id, session_id, data_mode, status, preset_id,"
            " preset_version, seed, engine_version, public_config_json, unavailable_json,"
            " horizon_ms, virtual_elapsed_ms, speed, resumed_at_wall_ms, revision,"
            " created_at, created_at_wall_ms, replay_id, metric_period_s)"
            " VALUES (?, ?, ?, 'running', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run.scenario_run_id,
                run.session_id,
                run.data_mode,
                run.preset_id,
                run.preset_version,
                seed,
                engine_version,
                json.dumps(run.public_config),
                json.dumps(run.unavailable),
                run.clock.horizon_ms,
                run.clock.virtual_elapsed_ms,
                run.clock.speed,
                run.clock.resumed_at_wall_ms,
                run.revision,
                _iso(run.created_at_wall_ms),
                run.created_at_wall_ms,
                run.replay_id,
                run.metric_period_s,
            ),
        )
        conn.execute(
            "INSERT INTO scenario_answer_keys (scenario_run_id, private_config_json,"
            " answer_key_json) VALUES (?, ?, ?)",
            (run.scenario_run_id, json.dumps(private_config), json.dumps(answer_key)),
        )
        conn.executemany(
            "INSERT INTO observations (scenario_run_id, seq, virtual_offset_ms, resource_id,"
            " event_type, channel, severity, correlation_id, payload_json)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    run.scenario_run_id,
                    event.seq,
                    event.virtual_offset_ms,
                    event.resource_id,
                    event.event_type,
                    event.channel,
                    event.severity,
                    event.correlation_id,
                    json.dumps(event.payload),
                )
                for event in events
            ),
        )
        conn.executemany(
            "INSERT INTO metric_points (scenario_run_id, resource_id, metric, virtual_offset_ms,"
            " statistic, period_seconds, unit, value, sample_count)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                (
                    run.scenario_run_id,
                    point.resource_id,
                    point.metric,
                    point.virtual_offset_ms,
                    point.statistic,
                    run.metric_period_s,
                    point.unit,
                    point.value,
                    point.sample_count,
                )
                for point in metrics
            ),
        )
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise


def get_run(conn: sqlite3.Connection, session_id: str, run_id: str) -> ScenarioRunRow | None:
    row = conn.execute(
        "SELECT * FROM scenario_runs WHERE id = ? AND session_id = ?", (run_id, session_id)
    ).fetchone()
    if row is None:
        return None
    return ScenarioRunRow(
        scenario_run_id=row["id"],
        session_id=row["session_id"],
        status="cancelled" if row["status"] == "cancelled" else "active",
        preset_id=row["preset_id"],
        preset_version=row["preset_version"],
        public_config=json.loads(row["public_config_json"]),
        unavailable=json.loads(row["unavailable_json"]),
        clock=ClockState(
            horizon_ms=row["horizon_ms"],
            virtual_elapsed_ms=row["virtual_elapsed_ms"],
            speed=row["speed"],
            resumed_at_wall_ms=row["resumed_at_wall_ms"],
        ),
        revision=row["revision"],
        created_at_wall_ms=row["created_at_wall_ms"],
        data_mode=row["data_mode"],
        replay_id=row["replay_id"],
        metric_period_s=row["metric_period_s"],
    )


def update_clock(
    conn: sqlite3.Connection,
    run_id: str,
    expected_revision: int,
    clock: ClockState,
    cancelled: bool = False,
) -> bool:
    """Optimistic update. Returns False when the revision is stale."""
    cursor = conn.execute(
        "UPDATE scenario_runs SET virtual_elapsed_ms = ?, speed = ?, resumed_at_wall_ms = ?,"
        " status = ?, revision = revision + 1"
        " WHERE id = ? AND revision = ? AND status != 'cancelled'",
        (
            clock.virtual_elapsed_ms,
            clock.speed,
            clock.resumed_at_wall_ms,
            "cancelled" if cancelled else "running",
            run_id,
            expected_revision,
        ),
    )
    return cursor.rowcount == 1


def list_events(
    conn: sqlite3.Connection,
    run_id: str,
    visible_until_ms: int,
    after_seq: int = -1,
    limit: int = 200,
    resource_id: str | None = None,
    channel: str | None = None,
    newest_first: bool = False,
    severities: tuple[str, ...] = (),
) -> list[ObservableEvent]:
    """Events at or before the virtual clock. Nothing from the future is ever returned."""
    clauses = ["scenario_run_id = ?", "virtual_offset_ms <= ?", "seq > ?"]
    params: list[object] = [run_id, visible_until_ms, after_seq]
    if resource_id is not None:
        clauses.append("resource_id = ?")
        params.append(resource_id)
    if channel is not None:
        clauses.append("channel = ?")
        params.append(channel)
    if severities:
        clauses.append(f"severity IN ({', '.join('?' for _ in severities)})")
        params.extend(severities)
    order = "DESC" if newest_first else "ASC"
    rows = conn.execute(
        "SELECT seq, virtual_offset_ms, event_type, resource_id, channel, severity,"
        f" correlation_id, payload_json FROM observations WHERE {' AND '.join(clauses)}"
        f" ORDER BY seq {order} LIMIT ?",
        (*params, limit),
    ).fetchall()
    return [
        ObservableEvent(
            seq=row["seq"],
            virtual_offset_ms=row["virtual_offset_ms"],
            event_type=row["event_type"],
            resource_id=row["resource_id"],
            channel=row["channel"],
            severity=row["severity"],
            correlation_id=row["correlation_id"],
            payload=json.loads(row["payload_json"]),
        )
        for row in rows
    ]


def list_metric_points(
    conn: sqlite3.Connection,
    run_id: str,
    visible_until_ms: int,
    resource_id: str,
    metric: str,
    statistic: str | None = None,
    from_ms: int = 0,
) -> list[MetricPoint]:
    clauses = [
        "scenario_run_id = ?",
        "virtual_offset_ms <= ?",
        "virtual_offset_ms > ?",
        "resource_id = ?",
        "metric = ?",
    ]
    params: list[object] = [run_id, visible_until_ms, from_ms, resource_id, metric]
    if statistic is not None:
        clauses.append("statistic = ?")
        params.append(statistic)
    rows = conn.execute(
        "SELECT virtual_offset_ms, resource_id, metric, statistic, unit, value, sample_count"
        f" FROM metric_points WHERE {' AND '.join(clauses)}"
        " ORDER BY statistic, virtual_offset_ms",
        params,
    ).fetchall()
    return [
        MetricPoint(
            virtual_offset_ms=row["virtual_offset_ms"],
            resource_id=row["resource_id"],
            metric=row["metric"],
            statistic=row["statistic"],
            unit=row["unit"],
            value=row["value"],
            sample_count=row["sample_count"],
        )
        for row in rows
    ]


def list_all_metric_points(
    conn: sqlite3.Connection, run_id: str, visible_until_ms: int
) -> list[MetricPoint]:
    """Every visible point of every metric, ordered so that each series is contiguous."""
    rows = conn.execute(
        "SELECT virtual_offset_ms, resource_id, metric, statistic, unit, value, sample_count"
        " FROM metric_points WHERE scenario_run_id = ? AND virtual_offset_ms <= ?"
        " ORDER BY resource_id, metric, statistic, virtual_offset_ms",
        (run_id, visible_until_ms),
    ).fetchall()
    return [
        MetricPoint(
            virtual_offset_ms=row["virtual_offset_ms"],
            resource_id=row["resource_id"],
            metric=row["metric"],
            statistic=row["statistic"],
            unit=row["unit"],
            value=row["value"],
            sample_count=row["sample_count"],
        )
        for row in rows
    ]


def purge_expired_sessions(conn: sqlite3.Connection, expired_before_ms: int) -> int:
    """Delete sessions that expired before then, with everything they own.

    Runs, telemetry, Investigations, events, Evidence and idempotency keys go with the
    session (foreign keys cascade). A session with an Investigation still queued or running
    is kept until that Investigation ends. Quota counters are kept: see `quota`.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        ids = [
            row["id"]
            for row in conn.execute(
                "SELECT id FROM sessions s WHERE expires_at < ? AND NOT EXISTS ("
                " SELECT 1 FROM investigations i WHERE i.session_id = s.id"
                " AND i.status IN ('queued', 'running')) LIMIT ?",
                (_iso(expired_before_ms), PURGE_BATCH),
            )
        ]
        conn.executemany("DELETE FROM sessions WHERE id = ?", ((i,) for i in ids))
        conn.execute("COMMIT")
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    return len(ids)
