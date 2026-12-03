"""Deterministic discrete-event simulation of the Cloud Sandbox.

The model is one order per message and one message per invocation, on a Standard queue
with a redrive policy. It does not model batching, partial batch responses, cold starts,
throttling or the scaling of the event source mapping.
"""

import hashlib
import heapq
import math
from collections import deque
from dataclasses import dataclass, field

from faultgraph.domain.errors import FaultGraphError
from faultgraph.scenarios.config import Deployment, ScenarioConfig

ENGINE_VERSION = "des-v1"
METRIC_PERIOD_S = 10
MAX_EVENTS = 250_000

ORDER_API = "order-api"
ORDER_QUEUE = "order-queue"
ORDER_DLQ = "order-dlq"
ORDER_WORKER = "order-worker"

_VALIDATION_MS = 50
_FIRST_WRITE_MS = 100
_METRIC, _ATTEMPT_END, _VISIBILITY, _ARRIVAL, _DEPLOYMENT = range(5)

_ERROR_TEXT = {
    "INVALID_PAYLOAD": "Order payload does not match schema version 1",
    "ACCESS_DENIED": (
        "User: arn:aws:sts::000000000000:assumed-role/order-worker-role/order-worker "
        "is not authorized to perform: dynamodb:PutItem on resource: "
        "arn:aws:dynamodb:us-east-1:000000000000:table/orders-table"
    ),
    "DOWNSTREAM_UNAVAILABLE": "Downstream dependency responded with HTTP 503",
}
_RETRYABLE = {"TASK_TIMEOUT", "DOWNSTREAM_UNAVAILABLE"}


class SimulationLimitError(FaultGraphError):
    """A simulation produced more events than the hard limit allows."""


@dataclass(frozen=True, slots=True)
class ObservableEvent:
    seq: int
    virtual_offset_ms: int
    event_type: str
    resource_id: str
    channel: str  # "log", "queue" or "deployment"
    severity: str
    correlation_id: str | None
    payload: dict[str, str | int | bool]


@dataclass(frozen=True, slots=True)
class MetricPoint:
    """One value for the period that ends at `virtual_offset_ms`. `None` means no data."""

    virtual_offset_ms: int
    resource_id: str
    metric: str
    statistic: str
    unit: str
    value: float | None
    sample_count: int


@dataclass(frozen=True, slots=True)
class SimulationSummary:
    accepted: int
    completed: int
    ready: int
    in_flight: int
    dead_lettered: int
    attempts: int
    errors_by_code: dict[str, int]
    max_concurrency: int


@dataclass(frozen=True, slots=True)
class SimulationResult:
    events: tuple[ObservableEvent, ...]
    metrics: tuple[MetricPoint, ...]
    summary: SimulationSummary


@dataclass(slots=True)
class _Message:
    order_n: int
    enqueued_ms: int
    receive_count: int = 0


@dataclass(slots=True)
class _Window:
    arrivals: int = 0
    sent: int = 0
    deleted: int = 0
    errors: int = 0
    durations: list[int] = field(default_factory=list)
    max_concurrency: int = 0


def _percent(seed: int, *parts: object) -> int:
    """A stable value in [0, 100) for a seed and a key. Never uses Python's `hash`."""
    key = ":".join(str(part) for part in (seed, *parts)).encode()
    return int.from_bytes(hashlib.sha256(key).digest()[:4], "big") % 100


def simulate(
    config: ScenarioConfig,
    deployments: tuple[Deployment, ...] = (),
    max_events: int = MAX_EVENTS,
) -> SimulationResult:
    """Run the whole simulation. Equal inputs always give an equal result."""
    horizon = config.virtual_duration_s * 1000
    period = METRIC_PERIOD_S * 1000
    rate = config.incoming_requests_per_min
    duration_ms = config.execution_duration_s * 1000
    timeout_ms = config.worker_timeout_s * 1000
    visibility_ms = config.visibility_timeout_s * 1000

    heap: list[tuple[int, int, int, object]] = []
    tie = 0

    def schedule(at_ms: int, kind: int, data: object = None) -> None:
        nonlocal tie
        tie += 1
        heapq.heappush(heap, (at_ms, kind, tie, data))

    events: list[ObservableEvent] = []
    metrics: list[MetricPoint] = []
    ready: deque[_Message] = deque()
    window = _Window()
    in_flight = busy = dead_lettered = completed = accepted = attempts = max_busy = 0
    errors_by_code: dict[str, int] = {}

    def emit(
        at_ms: int,
        event_type: str,
        resource_id: str,
        channel: str,
        order_n: int | None = None,
        severity: str = "info",
        **payload: str | int | bool,
    ) -> None:
        if len(events) >= max_events:
            raise SimulationLimitError(f"simulation exceeded {max_events} events")
        correlation = None
        if order_n is not None:
            correlation = f"cor_{order_n:05d}"
            payload = {"order_id": f"ord_{order_n:05d}", **payload}
        events.append(
            ObservableEvent(
                len(events), at_ms, event_type, resource_id, channel, severity, correlation, payload
            )
        )

    def outcome(message: _Message) -> tuple[int, str | None]:
        """How long the attempt runs and which error ends it. The earliest failure wins."""
        if _percent(config.seed, message.order_n, "payload") < config.payload_failure_percent:
            return _VALIDATION_MS, "INVALID_PAYLOAD"
        if not config.allow_dynamodb_write:
            return _FIRST_WRITE_MS, "ACCESS_DENIED"
        roll = _percent(config.seed, message.order_n, message.receive_count, "downstream")
        if roll < config.downstream_failure_percent and duration_ms // 2 < timeout_ms:
            return duration_ms // 2, "DOWNSTREAM_UNAVAILABLE"
        if duration_ms >= timeout_ms:
            return timeout_ms, "TASK_TIMEOUT"
        return duration_ms, None

    def dispatch(at_ms: int) -> None:
        nonlocal busy, in_flight, attempts, max_busy
        while busy < config.worker_concurrency and ready:
            message = ready.popleft()
            message.receive_count += 1
            busy += 1
            in_flight += 1
            attempts += 1
            max_busy = max(max_busy, busy)
            window.max_concurrency = max(window.max_concurrency, busy)
            emit(
                at_ms,
                "message.received",
                ORDER_QUEUE,
                "queue",
                message.order_n,
                receive_count=message.receive_count,
            )
            elapsed, error = outcome(message)
            schedule(at_ms + elapsed, _ATTEMPT_END, (message, elapsed, error))
            if error is not None:
                schedule(at_ms + visibility_ms, _VISIBILITY, message)

    def sample(at_ms: int) -> None:
        nonlocal window

        def point(
            resource: str, metric: str, stat: str, unit: str, value: float | None, n: int
        ) -> None:
            metrics.append(MetricPoint(at_ms, resource, metric, stat, unit, value, n))

        durations = sorted(window.durations)
        n = len(durations)
        point(ORDER_API, "Invocations", "Sum", "Count", window.arrivals, window.arrivals)
        point(ORDER_QUEUE, "NumberOfMessagesSent", "Sum", "Count", window.sent, window.sent)
        point(
            ORDER_QUEUE, "NumberOfMessagesDeleted", "Sum", "Count", window.deleted, window.deleted
        )
        point(ORDER_QUEUE, "ApproximateNumberOfMessagesVisible", "Sample", "Count", len(ready), 1)
        point(ORDER_QUEUE, "ApproximateNumberOfMessagesNotVisible", "Sample", "Count", in_flight, 1)
        oldest = min((message.enqueued_ms for message in ready), default=None)
        point(
            ORDER_QUEUE,
            "ApproximateAgeOfOldestMessage",
            "Sample",
            "Seconds",
            None if oldest is None else (at_ms - oldest) / 1000,
            0 if oldest is None else 1,
        )
        point(ORDER_DLQ, "ApproximateNumberOfMessagesVisible", "Sample", "Count", dead_lettered, 1)
        point(ORDER_WORKER, "Invocations", "Sum", "Count", n, n)
        point(ORDER_WORKER, "Errors", "Sum", "Count", window.errors, n)
        point(
            ORDER_WORKER,
            "Duration",
            "Average",
            "Milliseconds",
            sum(durations) / n if n else None,
            n,
        )
        point(
            ORDER_WORKER,
            "Duration",
            "p95",
            "Milliseconds",
            durations[max(0, math.ceil(0.95 * n) - 1)] if n else None,
            n,
        )
        point(ORDER_WORKER, "Duration", "Maximum", "Milliseconds", durations[-1] if n else None, n)
        point(
            ORDER_WORKER,
            "ConcurrentExecutions",
            "Maximum",
            "Count",
            max(window.max_concurrency, busy),
            1,
        )
        window = _Window(max_concurrency=busy)

    for at_ms in range(period, horizon + 1, period):
        schedule(at_ms, _METRIC)
    for deployment in deployments:
        schedule(deployment.virtual_offset_ms, _DEPLOYMENT, deployment)
    if rate > 0:
        schedule(0, _ARRIVAL, 0)

    while heap:
        at_ms, kind, _, data = heapq.heappop(heap)
        # A period is [start, end): the sample at `end` sees nothing that happens at `end`.
        if at_ms > horizon or (at_ms == horizon and kind != _METRIC):
            break
        if kind == _METRIC:
            sample(at_ms)
        elif kind == _DEPLOYMENT:
            assert isinstance(data, Deployment)
            emit(
                at_ms,
                "deployment.recorded",
                data.resource_id,
                "deployment",
                version=data.version,
            )
        elif kind == _ARRIVAL:
            assert isinstance(data, int)
            accepted += 1
            window.arrivals += 1
            window.sent += 1
            emit(at_ms, "order.accepted", ORDER_API, "log", data)
            emit(at_ms, "order.enqueued", ORDER_QUEUE, "queue", data)
            ready.append(_Message(order_n=data, enqueued_ms=at_ms))
            next_ms = (data + 1) * 60_000 // rate
            if next_ms < horizon:
                schedule(next_ms, _ARRIVAL, data + 1)
            dispatch(at_ms)
        elif kind == _ATTEMPT_END:
            assert isinstance(data, tuple)
            attempt: tuple[_Message, int, str | None] = data
            message, elapsed, error = attempt
            busy -= 1
            window.durations.append(elapsed)
            if error is None:
                in_flight -= 1
                completed += 1
                window.deleted += 1
                emit(
                    at_ms,
                    "order.completed",
                    ORDER_WORKER,
                    "log",
                    message.order_n,
                    duration_ms=elapsed,
                )
            else:
                window.errors += 1
                errors_by_code[error] = errors_by_code.get(error, 0) + 1
                text = (
                    _ERROR_TEXT.get(error) or f"Task timed out after {elapsed / 1000:.2f} seconds"
                )
                emit(
                    at_ms,
                    "order.processing_failed",
                    ORDER_WORKER,
                    "log",
                    message.order_n,
                    "error",
                    error_code=error,
                    duration_ms=elapsed,
                    message=text,
                    retryable=error in _RETRYABLE,
                    receive_count=message.receive_count,
                )
            dispatch(at_ms)
        else:
            assert isinstance(data, _Message)
            in_flight -= 1
            if data.receive_count >= config.max_receive_count:
                dead_lettered += 1
                emit(
                    at_ms,
                    "message.dead_lettered",
                    ORDER_DLQ,
                    "queue",
                    data.order_n,
                    "error",
                    receive_count=data.receive_count,
                )
            else:
                ready.append(data)
                emit(
                    at_ms,
                    "message.visible_again",
                    ORDER_QUEUE,
                    "queue",
                    data.order_n,
                    "warning",
                    receive_count=data.receive_count,
                )
            dispatch(at_ms)

    return SimulationResult(
        events=tuple(events),
        metrics=tuple(metrics),
        summary=SimulationSummary(
            accepted=accepted,
            completed=completed,
            ready=len(ready),
            in_flight=in_flight,
            dead_lettered=dead_lettered,
            attempts=attempts,
            errors_by_code=dict(sorted(errors_by_code.items())),
            max_concurrency=max_busy,
        ),
    )
