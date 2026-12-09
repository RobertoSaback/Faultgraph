"""Collects the lab's telemetry for a window and turns it into a sanitised Replay.

Everything is read through read-only calls. Names of deployed resources are replaced by
the Resource IDs the corpus uses, and account identifiers, ARNs, request ids and
addresses are removed. The export fails if anything of that kind is left.
"""

import json
import re
from datetime import UTC, datetime, timedelta
from typing import Any

from faultgraph.domain.errors import ConfigurationError
from faultgraph.lab.outputs import LabOutputs
from faultgraph.scenarios.engine import MetricPoint, ObservableEvent
from faultgraph.scenarios.replay import EMAIL, IPV6, Replay, ReplayManifest, leaks

PERIOD_S = 60  # CloudWatch publishes these metrics once a minute

# (resource id, namespace, metric, statistic, unit, statistic name in the Replay)
_LAMBDA = "AWS/Lambda"
_SQS = "AWS/SQS"
METRICS: tuple[tuple[str, str, str, str, str], ...] = (
    ("order-api", _LAMBDA, "Invocations", "Sum", "Count"),
    ("order-worker", _LAMBDA, "Invocations", "Sum", "Count"),
    ("order-worker", _LAMBDA, "Errors", "Sum", "Count"),
    ("order-worker", _LAMBDA, "Duration", "Average", "Milliseconds"),
    ("order-worker", _LAMBDA, "Duration", "Maximum", "Milliseconds"),
    ("order-worker", _LAMBDA, "Duration", "p95", "Milliseconds"),
    ("order-worker", _LAMBDA, "ConcurrentExecutions", "Maximum", "Count"),
    ("order-queue", _SQS, "NumberOfMessagesSent", "Sum", "Count"),
    ("order-queue", _SQS, "NumberOfMessagesDeleted", "Sum", "Count"),
    ("order-queue", _SQS, "ApproximateNumberOfMessagesVisible", "Maximum", "Count"),
    ("order-queue", _SQS, "ApproximateNumberOfMessagesNotVisible", "Maximum", "Count"),
    ("order-queue", _SQS, "ApproximateAgeOfOldestMessage", "Maximum", "Seconds"),
    ("order-dlq", _SQS, "ApproximateNumberOfMessagesVisible", "Maximum", "Count"),
)

_ARN = re.compile(r"arn:aws[a-z-]*:[^\s\"',)]*")
_ACCOUNT = re.compile(r"(?<!\d)\d{12}(?!\d)")
_UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")
_IPV4 = re.compile(r"(?<!\d)(?:\d{1,3}\.){3}\d{1,3}(?!\d)")
_ACCESS_KEY = re.compile(r"\b(?:AKIA|ASIA)[A-Z0-9]{16}\b")
_TIMEOUT = re.compile(r"Task timed out after ([0-9.]+) seconds")
# What current runtimes write when the platform stops an invocation: no "Task timed out"
# line, only the invocation's REPORT line with a status.
_REPORT_TIMEOUT = re.compile(r"^REPORT RequestId: (\S+)\s+Duration: ([0-9.]+) ms.*Status: timeout")
# Fields a log line may carry into the Replay. Anything else is dropped.
_FIELDS = (
    "order_id",
    "version",
    "error_code",
    "message",
    "retryable",
    "receive_count",
    "duration_ms",
)
_SEVERITIES = {"info", "warning", "error"}

SANITISATION = (
    "names of deployed resources replaced by the Resource IDs of the corpus",
    "ARNs replaced by the Resource ID they name, or removed",
    "account ids, request ids, IP addresses, e-mail addresses and access keys removed",
    "only allowlisted fields of structured log lines kept",
    "platform lines (START, END, REPORT, INIT) dropped, except the timeout notice",
)


def sanitise(text: str, names: dict[str, str]) -> str:
    """Remove what identifies the account, keeping what the sentence says."""

    def arn(match: re.Match[str]) -> str:
        found = match.group(0)
        for physical, logical in names.items():
            if physical in found:
                return logical + ("-role" if ":role/" in found or "assumed-role/" in found else "")
        return "[arn]"

    text = _ARN.sub(arn, text)
    for physical, logical in names.items():
        text = text.replace(physical, logical)
    text = _ACCESS_KEY.sub("[access-key]", text)
    text = _UUID.sub("[request-id]", text)
    text = _ACCOUNT.sub("[account]", text)
    text = EMAIL.sub("[email]", text)
    text = IPV6.sub("[address]", text)
    return _IPV4.sub("[address]", text)


def _metric_points(
    cloudwatch: Any, outputs: LabOutputs, start: datetime, end: datetime
) -> list[MetricPoint]:
    dimension = {
        "order-api": ("FunctionName", outputs.api_function),
        "order-worker": ("FunctionName", outputs.worker_function),
        "order-queue": ("QueueName", outputs.order_queue_name),
        "order-dlq": ("QueueName", outputs.order_dlq_name),
    }
    queries = [
        {
            "Id": f"m{index}",
            "MetricStat": {
                "Metric": {
                    "Namespace": namespace,
                    "MetricName": metric,
                    "Dimensions": [
                        {"Name": dimension[resource][0], "Value": dimension[resource][1]}
                    ],
                },
                "Period": PERIOD_S,
                "Stat": statistic,
            },
            "ReturnData": True,
        }
        for index, (resource, namespace, metric, statistic, _) in enumerate(METRICS)
    ]
    values: dict[str, dict[int, float]] = {}
    token: str | None = None
    while True:
        extra = {"NextToken": token} if token else {}
        page = cloudwatch.get_metric_data(
            MetricDataQueries=queries,
            StartTime=start,
            EndTime=end,
            ScanBy="TimestampAscending",
            **extra,
        )
        for result in page["MetricDataResults"]:
            series = values.setdefault(result["Id"], {})
            for stamp, value in zip(result["Timestamps"], result["Values"], strict=True):
                # CloudWatch stamps a period at its start; a Replay stores it at its end.
                offset = int((stamp - start).total_seconds()) + PERIOD_S
                series[offset * 1000] = round(float(value), 3)
        token = page.get("NextToken")
        if not token:
            break
    periods = int((end - start).total_seconds()) // PERIOD_S
    points = []
    for index, (resource, _, metric, statistic, unit) in enumerate(METRICS):
        series = values.get(f"m{index}", {})
        for period in range(1, periods + 1):
            offset_ms = period * PERIOD_S * 1000
            value = series.get(offset_ms)
            # No data point is stored as no data. It is never turned into a zero.
            points.append(
                MetricPoint(
                    virtual_offset_ms=offset_ms,
                    resource_id=resource,
                    metric=metric,
                    statistic=statistic,
                    unit=unit,
                    value=value,
                    sample_count=0 if value is None else 1,
                )
            )
    return points


def _log_events(logs: Any, group: str, start: datetime, end: datetime) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    token: str | None = None
    while True:
        extra = {"nextToken": token} if token else {}
        page = logs.filter_log_events(
            logGroupName=group,
            startTime=int(start.timestamp() * 1000),
            endTime=int(end.timestamp() * 1000),
            **extra,
        )
        events.extend(page.get("events", []))
        token = page.get("nextToken")
        if not token:
            return events


def _from_log(
    raw: dict[str, Any], resource: str, start: datetime, names: dict[str, str]
) -> tuple[int, dict[str, Any]] | None:
    """One CloudWatch log event as the fields of an ObservableEvent, or None to drop it."""
    offset_ms = int(raw["timestamp"]) - int(start.timestamp() * 1000)
    message = str(raw.get("message", "")).strip()
    timeout = _TIMEOUT.search(message)
    report = _REPORT_TIMEOUT.search(message)
    if timeout or report:
        # Written by the Lambda platform, not by the function, when it stops an invocation.
        seconds = float(report.group(2)) / 1000 if report else float(timeout.group(1))  # type: ignore[union-attr]
        return offset_ms, {
            "event_type": "invocation.timed_out",
            "resource_id": resource,
            "severity": "error",
            "correlation_id": None,
            "payload": {
                "error_code": "TASK_TIMEOUT",
                "message": f"Task timed out after {seconds:.2f} seconds",
                "duration_ms": int(seconds * 1000),
                "retryable": True,
            },
        }
    if not message.startswith("{"):
        return None
    try:
        record = json.loads(message)
    except ValueError:
        return None
    if not isinstance(record, dict) or not isinstance(record.get("event_type"), str):
        return None
    payload: dict[str, str | int | bool] = {}
    for field in _FIELDS:
        value = record.get(field)
        if isinstance(value, bool | int):
            payload[field] = value
        elif isinstance(value, str):
            payload[field] = sanitise(value, names)
    severity = record.get("severity")
    correlation = record.get("correlation_id")
    return offset_ms, {
        "event_type": record["event_type"],
        "resource_id": resource,
        "severity": severity if severity in _SEVERITIES else "info",
        "correlation_id": correlation if isinstance(correlation, str) else None,
        "payload": payload,
    }


def _deployment(
    lambda_client: Any, function: str, resource: str, start: datetime, end: datetime
) -> tuple[int, dict[str, Any]] | None:
    """The last deployment of a function, when it happened inside the window."""
    config = lambda_client.get_function_configuration(FunctionName=function)
    modified = datetime.fromisoformat(config["LastModified"].replace("+0000", "+00:00"))
    if not start <= modified <= end:
        return None
    version = config.get("Environment", {}).get("Variables", {}).get("WORKER_VERSION", "unknown")
    return int((modified - start).total_seconds() * 1000), {
        "event_type": "deployment.recorded",
        "resource_id": resource,
        "severity": "info",
        "correlation_id": None,
        "payload": {"version": str(version)},
    }


def collect(
    cloudwatch: Any,
    logs: Any,
    lambda_client: Any,
    outputs: LabOutputs,
    start: datetime,
    end: datetime,
    replay_id: str,
    title: str,
    description: str,
    procedure: tuple[str, ...] = (),
) -> Replay:
    """Read the window's telemetry and build the Replay. Nothing is written."""
    start = start.astimezone(UTC).replace(second=0, microsecond=0)
    end = end.astimezone(UTC).replace(second=0, microsecond=0)
    duration = int((end - start).total_seconds())
    if not 2 * PERIOD_S <= duration <= 7200:
        raise ConfigurationError("the window must be between two minutes and two hours long")
    if end > datetime.now(UTC) - timedelta(minutes=3):
        raise ConfigurationError(
            "the window ends less than three minutes ago; CloudWatch may not have its last "
            "data points yet"
        )
    names = outputs.physical_names
    found: list[tuple[int, int, dict[str, Any]]] = []
    for group, resource in (
        (outputs.api_log_group, "order-api"),
        (outputs.worker_log_group, "order-worker"),
    ):
        stopped: set[str] = set()
        for raw in _log_events(logs, group, start, end):
            item = _from_log(raw, resource, start, names)
            if item is None or not 0 <= item[0] <= duration * 1000:
                continue
            if item[1]["event_type"] == "invocation.timed_out":
                # A runtime may write both the notice and the REPORT line for one invocation.
                request = _UUID.search(str(raw.get("message", "")))
                key = request.group(0) if request else f"{item[0]}"
                if key in stopped:
                    continue
                stopped.add(key)
            found.append((item[0], 1, {**item[1], "channel": "log"}))
    deployment = _deployment(lambda_client, outputs.worker_function, "order-worker", start, end)
    if deployment is not None:
        found.append((deployment[0], 0, {**deployment[1], "channel": "deployment"}))
    found.sort(key=lambda entry: (entry[0], entry[1]))
    events = tuple(
        ObservableEvent(seq=seq, virtual_offset_ms=offset, **fields)
        for seq, (offset, _, fields) in enumerate(found, 1)
    )
    metrics = tuple(_metric_points(cloudwatch, outputs, start, end))
    manifest = ReplayManifest(
        replay_id=replay_id,
        title=title,
        description=description,
        origin="aws",
        region=outputs.region,
        captured_from=start.isoformat(timespec="seconds"),
        captured_to=end.isoformat(timespec="seconds"),
        exported_at=datetime.now(UTC).isoformat(timespec="seconds"),
        duration_s=duration,
        metric_period_s=PERIOD_S,
        event_count=len(events),
        metric_point_count=len(metrics),
        procedure=tuple(sanitise(step, names) for step in procedure),
        sanitisation=SANITISATION,
        unavailable={"logs": [], "deployments": False, "metrics": []},
    )
    replay = Replay(manifest=manifest, events=events, metrics=metrics)
    text = (
        manifest.model_dump_json()
        + json.dumps([event.payload for event in events])
        + json.dumps([point.value for point in metrics])
    )
    leaked = leaks(text.replace(manifest.exported_at, "").replace(manifest.captured_from, ""))
    if leaked:
        raise ConfigurationError(
            f"the export still holds {', '.join(leaked)} after sanitisation; nothing was written"
        )
    return replay
