"""Read-only telemetry over the stored Observations of a Scenario Run.

The run may be a simulation or the reproduction of a Replay; both are stored the same
way, and every Evidence says which of the two it came from.
"""

import hashlib
import json
import time
from datetime import UTC, datetime
from pathlib import Path

from pydantic import JsonValue

from faultgraph.domain.enums import EvidenceKind, EvidenceOrigin, ToolStatus
from faultgraph.domain.models import Evidence, TimeRange, ToolResult
from faultgraph.providers.telemetry import ObservationContext
from faultgraph.scenarios.engine import ObservableEvent
from faultgraph.scenarios.topology import RESOURCES
from faultgraph.storage import db, scenario_store
from faultgraph.storage.scenario_store import ScenarioRunRow

MAX_LOG_LINES = 50
MAX_METRICS = 5


def _clock(offset_ms: int) -> str:
    seconds = offset_ms // 1000
    return f"T+{seconds // 60:02d}:{seconds % 60:02d}"


class StoredTelemetryProvider:
    """Implements `TelemetryProvider`. It never returns anything past the frozen clock."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path

    async def list_resources(self, context: ObservationContext) -> ToolResult:
        started = time.perf_counter()
        run = self._run(context)
        if run is None:
            return self._denied("list_resources", started)
        evidence = tuple(
            self._evidence(
                context,
                run,
                EvidenceKind.RESOURCE_CONFIG,
                f"inventory:{resource.resource_id}",
                f"{resource.resource_id} ({resource.service}): {resource.role}",
                resource.resource_id,
                None,
                {"service": resource.service, "role": resource.role},
            )
            for resource in RESOURCES
            if resource.resource_id in context.allowed_resource_ids
        )
        return self._result("list_resources", started, evidence)

    async def get_metrics(
        self,
        context: ObservationContext,
        resource_id: str,
        metrics: tuple[str, ...],
        time_range: TimeRange,
        period_seconds: int,
    ) -> ToolResult:
        started = time.perf_counter()
        run = self._run(context)
        if run is None or resource_id not in context.allowed_resource_ids:
            return self._denied("get_metrics", started)
        start_ms, end_ms = self._window(context, run, time_range)
        unavailable = {tuple(pair) for pair in run.unavailable.get("metrics", [])}  # type: ignore[attr-defined]
        evidence: list[Evidence] = []
        missing: list[str] = []
        conn = db.connect(self._db_path)
        try:
            for metric in metrics[:MAX_METRICS]:
                if (resource_id, metric) in unavailable:
                    missing.append(f"metric {metric} of {resource_id} is unavailable")
                    continue
                points = scenario_store.list_metric_points(
                    conn, run.scenario_run_id, end_ms, resource_id, metric, from_ms=start_ms
                )
                if not points:
                    missing.append(f"no data points for {metric} of {resource_id} in the window")
                    continue
                for statistic in dict.fromkeys(point.statistic for point in points):
                    series = [point for point in points if point.statistic == statistic]
                    values = ", ".join(
                        f"{_clock(p.virtual_offset_ms)}="
                        + ("no data" if p.value is None else f"{p.value:g}")
                        for p in series
                    )
                    evidence.append(
                        self._evidence(
                            context,
                            run,
                            EvidenceKind.METRIC,
                            f"metric:{resource_id}:{metric}:{statistic}:{start_ms}-{end_ms}",
                            f"{resource_id} {metric} ({statistic}, {series[0].unit}, "
                            f"{run.metric_period_s}s periods, value at period end): {values}",
                            resource_id,
                            series[-1].virtual_offset_ms,
                            {
                                "metric": metric,
                                "statistic": statistic,
                                "unit": series[0].unit,
                                "period_s": run.metric_period_s,
                                "points": [[p.virtual_offset_ms, p.value] for p in series],
                            },
                        )
                    )
        finally:
            conn.close()
        return self._result("get_metrics", started, tuple(evidence), tuple(missing))

    async def get_recent_logs(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange, limit: int
    ) -> ToolResult:
        started = time.perf_counter()
        run = self._run(context)
        if run is None or resource_id not in context.allowed_resource_ids:
            return self._denied("get_recent_logs", started)
        if resource_id in run.unavailable.get("logs", []):  # type: ignore[operator]
            return self._unavailable("get_recent_logs", started, f"logs of {resource_id}")
        start_ms, end_ms = self._window(context, run, time_range)
        conn = db.connect(self._db_path)
        try:
            events = scenario_store.list_events(
                conn,
                run.scenario_run_id,
                end_ms,
                limit=max(1, min(limit, MAX_LOG_LINES)),
                resource_id=resource_id,
                channel="log",
                newest_first=True,
            )
        finally:
            conn.close()
        events = [event for event in events if event.virtual_offset_ms >= start_ms]
        evidence = tuple(
            self._evidence(
                context,
                run,
                EvidenceKind.LOG,
                f"event:{event.seq}",
                self._log_line(event),
                resource_id,
                event.virtual_offset_ms,
                {
                    "event_type": event.event_type,
                    "severity": event.severity,
                    "offset_ms": event.virtual_offset_ms,
                    **event.payload,
                },
            )
            for event in reversed(events)
        )
        return self._result("get_recent_logs", started, evidence)

    async def get_queue_status(self, context: ObservationContext, queue_id: str) -> ToolResult:
        started = time.perf_counter()
        run = self._run(context)
        if run is None or queue_id not in context.allowed_resource_ids:
            return self._denied("get_queue_status", started)
        end_ms = self._visible_until(context, run)
        sample_ms = end_ms - end_ms % (run.metric_period_s * 1000)
        parts: list[str] = []
        values: dict[str, JsonValue] = {"offset_ms": sample_ms}
        conn = db.connect(self._db_path)
        try:
            for metric in (
                "ApproximateNumberOfMessagesVisible",
                "ApproximateNumberOfMessagesNotVisible",
                "ApproximateAgeOfOldestMessage",
            ):
                points = scenario_store.list_metric_points(
                    conn, run.scenario_run_id, end_ms, queue_id, metric, from_ms=sample_ms - 1
                )
                if points:
                    value = points[-1].value
                    shown = "no data" if value is None else f"{value:g} {points[-1].unit}"
                    parts.append(f"{metric}={shown}")
                    values[metric] = value
        finally:
            conn.close()
        if not parts:
            return self._result(
                "get_queue_status", started, (), (f"no samples yet for {queue_id}",)
            )
        evidence = self._evidence(
            context,
            run,
            EvidenceKind.METRIC,
            f"queue:{queue_id}:{sample_ms}",
            f"{queue_id} at {_clock(sample_ms)} (approximate): " + ", ".join(parts),
            queue_id,
            sample_ms,
            values,
        )
        return self._result("get_queue_status", started, (evidence,))

    async def get_deployments(
        self, context: ObservationContext, resource_id: str, time_range: TimeRange
    ) -> ToolResult:
        started = time.perf_counter()
        run = self._run(context)
        if run is None or resource_id not in context.allowed_resource_ids:
            return self._denied("get_deployments", started)
        if run.unavailable.get("deployments"):
            return self._unavailable("get_deployments", started, "deployment records")
        start_ms, end_ms = self._window(context, run, time_range)
        conn = db.connect(self._db_path)
        try:
            events = scenario_store.list_events(
                conn,
                run.scenario_run_id,
                end_ms,
                limit=20,
                resource_id=resource_id,
                channel="deployment",
            )
        finally:
            conn.close()
        evidence = tuple(
            self._evidence(
                context,
                run,
                EvidenceKind.EVENT,
                f"event:{event.seq}",
                f"[{_clock(event.virtual_offset_ms)}] {resource_id} deployed version "
                f"{event.payload.get('version')}",
                resource_id,
                event.virtual_offset_ms,
                {"version": event.payload.get("version"), "offset_ms": event.virtual_offset_ms},
            )
            for event in events
            if event.virtual_offset_ms >= start_ms
        )
        return self._result("get_deployments", started, evidence)

    # Helpers

    def _run(self, context: ObservationContext) -> ScenarioRunRow | None:
        conn = db.connect(self._db_path)
        try:
            return scenario_store.get_run(conn, context.session_id, context.scenario_run_id)
        finally:
            conn.close()

    @staticmethod
    def _visible_until(context: ObservationContext, run: ScenarioRunRow) -> int:
        return max(0, min(context.visible_until_ms, run.clock.horizon_ms))

    def _window(
        self, context: ObservationContext, run: ScenarioRunRow, time_range: TimeRange
    ) -> tuple[int, int]:
        """Translate a wall-clock range into virtual offsets, clamped to the frozen clock."""
        base = run.created_at_wall_ms
        start = int(time_range.start.timestamp() * 1000) - base
        end = int(time_range.end.timestamp() * 1000) - base
        visible = self._visible_until(context, run)
        return max(0, start), max(0, min(end, visible))

    @staticmethod
    def _log_line(event: ObservableEvent) -> str:
        fields = " ".join(
            f"{key}={json.dumps(value) if isinstance(value, str) and ' ' in value else value}"
            for key, value in event.payload.items()
        )
        return (
            f"[{_clock(event.virtual_offset_ms)}] {event.severity.upper()} "
            f"{event.event_type} {fields}"
        )

    @staticmethod
    def _evidence(
        context: ObservationContext,
        run: ScenarioRunRow,
        kind: EvidenceKind,
        source_ref: str,
        text: str,
        resource_id: str,
        offset_ms: int | None,
        data: dict[str, JsonValue] | None = None,
    ) -> Evidence:
        base = run.created_at_wall_ms
        digest = hashlib.sha256(f"{run.scenario_run_id}:{source_ref}".encode()).hexdigest()[:10]
        return Evidence(
            evidence_id=f"ev_{digest}",
            kind=kind,
            origin=EvidenceOrigin(run.data_mode),
            source=("replay" if run.replay_id else "simulation") + f".{resource_id}",
            source_ref=source_ref,
            text=text,
            resource_id=resource_id,
            event_time=None
            if offset_ms is None
            else datetime.fromtimestamp((base + offset_ms) / 1000, UTC),
            observed_at=datetime.fromtimestamp(
                (base + min(context.visible_until_ms, run.clock.horizon_ms)) / 1000, UTC
            ),
            snapshot_id=context.snapshot_id,
            data=data,
        )

    @staticmethod
    def _result(
        tool: str,
        started: float,
        evidence: tuple[Evidence, ...],
        missing: tuple[str, ...] = (),
    ) -> ToolResult:
        if evidence and missing:
            status = ToolStatus.PARTIAL
        elif evidence:
            status = ToolStatus.OK
        else:
            status = ToolStatus.EMPTY
        return ToolResult(
            tool_name=tool,
            status=status,
            evidence=evidence,
            missing=missing,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )

    @staticmethod
    def _denied(tool: str, started: float) -> ToolResult:
        return ToolResult(
            tool_name=tool,
            status=ToolStatus.DENIED,
            latency_ms=int((time.perf_counter() - started) * 1000),
            error_code="NOT_AUTHORIZED",
        )

    @staticmethod
    def _unavailable(tool: str, started: float, what: str) -> ToolResult:
        # An unavailable source is an error, never an empty result: empty would read as
        # "nothing happened".
        return ToolResult(
            tool_name=tool,
            status=ToolStatus.ERROR,
            missing=(f"{what} are unavailable",),
            latency_ms=int((time.perf_counter() - started) * 1000),
            error_code="SOURCE_UNAVAILABLE",
        )
