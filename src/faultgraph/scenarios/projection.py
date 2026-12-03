"""Turns a full simulation into what an observer is allowed to see."""

from dataclasses import replace

from faultgraph.scenarios.config import ScenarioConfig, TelemetryGaps
from faultgraph.scenarios.engine import (
    MetricPoint,
    ObservableEvent,
    SimulationResult,
    SimulationSummary,
)


def apply_gaps(
    result: SimulationResult, gaps: TelemetryGaps
) -> tuple[tuple[ObservableEvent, ...], tuple[MetricPoint, ...]]:
    """Drop the telemetry that the gaps withhold and renumber the remaining events."""
    hidden_logs = set(gaps.logs_unavailable_for)
    hidden_metrics = set(gaps.metrics_unavailable)
    kept = [
        event
        for event in result.events
        if not (event.channel == "log" and event.resource_id in hidden_logs)
        and not (event.channel == "deployment" and gaps.deployments_unavailable)
    ]
    events = tuple(replace(event, seq=seq) for seq, event in enumerate(kept))
    metrics = tuple(
        point for point in result.metrics if (point.resource_id, point.metric) not in hidden_metrics
    )
    return events, metrics


def answer_key(
    config: ScenarioConfig, summary: SimulationSummary, gaps: TelemetryGaps
) -> dict[str, object]:
    """What was injected and what it caused. Private: never shown to the investigator."""
    conditions = []
    if config.payload_failure_percent:
        conditions.append("invalid_payload")
    if not config.allow_dynamodb_write:
        conditions.append("access_denied")
    if config.downstream_failure_percent:
        conditions.append("downstream_failure")
    if config.execution_duration_s >= config.worker_timeout_s:
        conditions.append("timeout")
    capacity = config.worker_concurrency * 60 / config.execution_duration_s
    if config.incoming_requests_per_min > capacity:
        conditions.append("arrivals_exceed_capacity")
    return {
        "conditions": conditions or ["healthy"],
        "errors_by_code": summary.errors_by_code,
        "accepted": summary.accepted,
        "completed": summary.completed,
        "ready_at_end": summary.ready,
        "dead_lettered": summary.dead_lettered,
        "gaps": gaps.model_dump(mode="json"),
    }
