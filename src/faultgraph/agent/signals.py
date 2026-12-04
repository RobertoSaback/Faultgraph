"""Facts computed from Observations by code.

They feed the gate, give the model numbers it does not have to derive, and are the
answer of last resort when no model output survives verification.
"""

from collections import Counter
from collections.abc import Sequence

from faultgraph.agent.schemas import Signal
from faultgraph.domain.enums import EvidenceKind
from faultgraph.domain.models import Evidence

WORKER = "order-worker"
QUEUE = "order-queue"
DLQ = "order-dlq"
VISIBLE = "ApproximateNumberOfMessagesVisible"
MIN_BACKLOG_GROWTH = 10
OLD_MESSAGE_SECONDS = 60


def clock(offset_ms: int) -> str:
    seconds = offset_ms // 1000
    return f"T+{seconds // 60:02d}:{seconds % 60:02d}"


def number(value: float) -> str:
    return f"{value:g}"


Points = list[tuple[int, float | None]]


def series(
    evidence: Sequence[Evidence], resource: str, metric: str, statistic: str
) -> tuple[Evidence, Points] | None:
    for item in evidence:
        data = item.data
        if (
            item.kind is EvidenceKind.METRIC
            and data is not None
            and item.resource_id == resource
            and data.get("metric") == metric
            and data.get("statistic") == statistic
        ):
            raw = data.get("points")
            if isinstance(raw, list):
                points: Points = []
                for pair in raw:
                    if isinstance(pair, list) and len(pair) == 2 and isinstance(pair[0], int):
                        value = pair[1]
                        points.append(
                            (pair[0], float(value) if isinstance(value, int | float) else None)
                        )
                if points:
                    return item, points
    return None


def _values(points: Points) -> list[float]:
    return [value for _, value in points if value is not None]


def _span(points: Points) -> str:
    return f"between {clock(points[0][0])} and {clock(points[-1][0])}"


def derive_signals(evidence: Sequence[Evidence]) -> tuple[Signal, ...]:
    signals: list[Signal] = []

    invocations = series(evidence, WORKER, "Invocations", "Sum")
    errors = series(evidence, WORKER, "Errors", "Sum")
    if errors is not None:
        failed = sum(_values(errors[1]))
        ids = [errors[0].evidence_id]
        total = None
        if invocations is not None:
            total = sum(_values(invocations[1]))
            ids.append(invocations[0].evidence_id)
        of_total = f" out of {number(total)} finished invocations" if total is not None else ""
        if failed > 0:
            signals.append(
                Signal(
                    code="WORKER_ERRORS",
                    text=f"{WORKER} recorded {number(failed)} failed invocations{of_total} "
                    f"{_span(errors[1])}.",
                    evidence_ids=tuple(ids),
                    is_failure=True,
                )
            )
        elif total:
            signals.append(
                Signal(
                    code="NO_WORKER_ERRORS",
                    text=f"{WORKER} finished {number(total)} invocations with no errors "
                    f"{_span(errors[1])}.",
                    evidence_ids=tuple(ids),
                )
            )
    if invocations is not None and sum(_values(invocations[1])) == 0:
        signals.append(
            Signal(
                code="NO_INVOCATIONS",
                text=f"{WORKER} finished no invocations {_span(invocations[1])}.",
                evidence_ids=(invocations[0].evidence_id,),
            )
        )

    for statistic in ("p95", "Maximum"):
        duration = series(evidence, WORKER, "Duration", statistic)
        if duration is not None and _values(duration[1]):
            signals.append(
                Signal(
                    code=f"WORKER_DURATION_{statistic.upper()}",
                    text=f"{WORKER} Duration ({statistic}) peaked at "
                    f"{number(max(_values(duration[1])))} ms {_span(duration[1])}.",
                    evidence_ids=(duration[0].evidence_id,),
                )
            )
            break

    # A simulation samples the queue; a replay of CloudWatch data holds each minute's maximum.
    visible = series(evidence, QUEUE, VISIBLE, "Sample") or series(
        evidence, QUEUE, VISIBLE, "Maximum"
    )
    if visible is not None and len(_values(visible[1])) >= 3:
        values = _values(visible[1])
        growing = values[-1] - values[0] >= MIN_BACKLOG_GROWTH and values[-1] >= max(values) * 0.9
        if growing:
            signals.append(
                Signal(
                    code="BACKLOG_GROWING",
                    text=f"Messages waiting in {QUEUE} rose from {number(values[0])} to "
                    f"{number(values[-1])} {_span(visible[1])}.",
                    evidence_ids=(visible[0].evidence_id,),
                    is_failure=True,
                )
            )
        else:
            signals.append(
                Signal(
                    code="BACKLOG_NOT_GROWING",
                    text=f"Messages waiting in {QUEUE} stayed between {number(min(values))} and "
                    f"{number(max(values))} {_span(visible[1])}, ending at {number(values[-1])}.",
                    evidence_ids=(visible[0].evidence_id,),
                )
            )

    sent = series(evidence, QUEUE, "NumberOfMessagesSent", "Sum")
    deleted = series(evidence, QUEUE, "NumberOfMessagesDeleted", "Sum")
    if sent is not None and deleted is not None:
        arrived, done = sum(_values(sent[1])), sum(_values(deleted[1]))
        signals.append(
            Signal(
                code="ARRIVALS_EXCEED_COMPLETIONS" if arrived > done * 1.1 + 5 else "FLOW_BALANCED",
                text=f"{QUEUE} received {number(arrived)} messages and {number(done)} were "
                f"deleted after successful processing {_span(sent[1])}.",
                evidence_ids=(sent[0].evidence_id, deleted[0].evidence_id),
                is_failure=arrived > done * 1.1 + 5,
            )
        )

    age = series(evidence, QUEUE, "ApproximateAgeOfOldestMessage", "Sample") or series(
        evidence, QUEUE, "ApproximateAgeOfOldestMessage", "Maximum"
    )
    if age is not None and _values(age[1]) and _values(age[1])[-1] >= OLD_MESSAGE_SECONDS:
        signals.append(
            Signal(
                code="OLD_MESSAGES",
                text=f"The oldest message waiting in {QUEUE} was {number(_values(age[1])[-1])} "
                f"seconds old at {clock(age[1][-1][0])}.",
                evidence_ids=(age[0].evidence_id,),
                is_failure=True,
            )
        )

    signals.extend(_queue_signals(evidence))
    signals.extend(_log_signals(evidence))

    for item in evidence:
        if item.kind is EvidenceKind.EVENT and item.data and item.data.get("version"):
            signals.append(
                Signal(
                    code="DEPLOYMENT_RECORDED",
                    text=f"{item.resource_id} version {item.data['version']} was deployed at "
                    f"{clock(int(str(item.data.get('offset_ms', 0))))}.",
                    evidence_ids=(item.evidence_id,),
                )
            )
    return tuple(signals)


def _queue_signals(evidence: Sequence[Evidence]) -> list[Signal]:
    signals: list[Signal] = []
    for item in evidence:
        data = item.data
        if item.kind is not EvidenceKind.METRIC or data is None or "points" in data:
            continue
        waiting = data.get(VISIBLE)
        if not isinstance(waiting, int | float):
            continue
        at = clock(int(str(data.get("offset_ms", 0))))
        if item.resource_id == DLQ:
            signals.append(
                Signal(
                    code="DLQ_NOT_EMPTY" if waiting > 0 else "DLQ_EMPTY",
                    text=f"{DLQ} held {number(waiting)} messages at {at} (approximate).",
                    evidence_ids=(item.evidence_id,),
                    is_failure=waiting > 0,
                )
            )
        else:
            in_flight = data.get("ApproximateNumberOfMessagesNotVisible")
            extra = (
                f" and {number(in_flight)} in flight" if isinstance(in_flight, int | float) else ""
            )
            signals.append(
                Signal(
                    code="QUEUE_STATUS",
                    text=f"{item.resource_id} had {number(waiting)} messages waiting{extra} at "
                    f"{at} (approximate).",
                    evidence_ids=(item.evidence_id,),
                )
            )
    return signals


def _log_signals(evidence: Sequence[Evidence]) -> list[Signal]:
    signals: list[Signal] = []
    by_resource: dict[str, list[Evidence]] = {}
    for item in evidence:
        if item.kind is EvidenceKind.LOG and item.resource_id and item.data:
            by_resource.setdefault(item.resource_id, []).append(item)
    for resource, logs in by_resource.items():
        codes = Counter(
            str(item.data["error_code"]) for item in logs if item.data and "error_code" in item.data
        )
        if not codes:
            signals.append(
                Signal(
                    code="NO_ERROR_LOGS",
                    text=f"None of the {len(logs)} most recent {resource} log records is an error.",
                    evidence_ids=tuple(item.evidence_id for item in logs[-2:]),
                )
            )
            continue
        for error_code, count in codes.most_common(3):
            examples = [
                item for item in logs if item.data and item.data.get("error_code") == error_code
            ]
            message = examples[-1].data.get("message") if examples[-1].data else None
            quoted = f' ("{message}")' if message else ""
            signals.append(
                Signal(
                    code=f"ERROR_LOGS:{error_code}",
                    text=f"{count} of the {len(logs)} most recent {resource} log records are "
                    f"failures with error code {error_code}{quoted}.",
                    evidence_ids=tuple(item.evidence_id for item in examples[-3:]),
                    is_failure=True,
                )
            )
    return signals
