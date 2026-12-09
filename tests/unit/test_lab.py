"""The lab's Lambda code and operator tools, exercised without AWS."""

import importlib.util
import io
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from faultgraph.domain.errors import ConfigurationError
from faultgraph.lab.export import collect, sanitise
from faultgraph.lab.leftovers import tagged_resources
from faultgraph.lab.outputs import LabOutputs, guard, load_outputs
from faultgraph.lab.smoke import completed_orders, order, send_orders
from faultgraph.scenarios.replay import load_replay, write_replay

REPO = Path(__file__).resolve().parents[2]
ACCOUNT = "123456789012"
OUTPUTS = LabOutputs(
    account_id=ACCOUNT,
    region="us-east-1",
    worker_version="v2",
    api_function="faultgraph-lab-order-api",
    worker_function="faultgraph-lab-order-worker",
    api_log_group="/aws/lambda/faultgraph-lab-order-api",
    worker_log_group="/aws/lambda/faultgraph-lab-order-worker",
    order_queue_name="faultgraph-lab-order-queue",
    order_queue_url=f"https://sqs.us-east-1.amazonaws.com/{ACCOUNT}/faultgraph-lab-order-queue",
    order_dlq_name="faultgraph-lab-order-dlq",
    orders_table="faultgraph-lab-orders",
    reports_bucket="faultgraph-lab-reports-20261205",
    telemetry_role_arn=f"arn:aws:iam::{ACCOUNT}:role/faultgraph-lab-telemetry",
)


def _load(name: str) -> ModuleType:
    path = REPO / "infra" / "lambda" / name / "handler.py"
    spec = importlib.util.spec_from_file_location(f"lab_{name}", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AwsError(Exception):
    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.response = {"Error": {"Code": code}}


class Recorder:
    """Stands in for a boto3 client: records calls and fails where told to."""

    def __init__(self, fail: dict[str, Exception] | None = None) -> None:
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.fail = fail or {}

    def __getattr__(self, name: str) -> Any:
        def call(**kwargs: Any) -> dict[str, Any]:
            self.calls.append((name, kwargs))
            if name in self.fail:
                raise self.fail[name]
            return {}

        return call


def _logged(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()]


# order-api


def test_order_api_enqueues_a_valid_order_and_rejects_an_invalid_one(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    api = _load("order_api")
    queue = Recorder()
    monkeypatch.setattr(api, "_sqs", queue)
    monkeypatch.setenv("ORDER_QUEUE_URL", "queue-url")

    assert api.handler({"order": order("b1", 0)}, None) == {
        "accepted": True,
        "order_id": "ord_b1_000",
    }
    assert json.loads(queue.calls[0][1]["MessageBody"])["correlation_id"] == "cor_b1_000"

    bad = {**order("b1", 1), "items": [{"sku": "x", "quantity": 0}], "schema_version": 2}
    answer = api.handler({"order": bad}, None)
    assert answer["accepted"] is False and len(answer["problems"]) == 2
    assert len(queue.calls) == 1
    assert api.handler({}, None)["accepted"] is False

    events = [record["event_type"] for record in _logged(capsys)]
    assert events == ["order.accepted", "order.rejected", "order.rejected"]


# order-worker


def _record(body: Any, receives: int = 1) -> dict[str, Any]:
    text = body if isinstance(body, str) else json.dumps(body)
    return {"body": text, "attributes": {"ApproximateReceiveCount": str(receives)}}


@pytest.fixture
def worker(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    module = _load("order_worker")
    monkeypatch.setenv("ORDERS_TABLE", "orders")
    monkeypatch.setenv("REPORTS_BUCKET", "reports")
    monkeypatch.setenv("WORKER_VERSION", "v2")
    return module


def test_the_worker_completes_an_order_once(
    worker: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    table, bucket = Recorder(), Recorder()
    worker._clients.update(dynamodb=table, s3=bucket)
    worker.handler({"Records": [_record(order("b1", 0))]}, None)

    put = table.calls[0][1]
    assert put["ConditionExpression"] == "attribute_not_exists(order_id)"
    assert bucket.calls[0][1]["Key"] == "reports/ord_b1_000.json"
    logged = _logged(capsys)
    assert [r["event_type"] for r in logged] == ["message.received", "order.completed"]
    assert all(r["version"] == "v2" and r["resource_id"] == "order-worker" for r in logged)

    # The same message again: the conditional write fails, and that is a success.
    worker._clients["dynamodb"] = Recorder(
        {"put_item": AwsError("ConditionalCheckFailedException")}
    )
    worker.handler({"Records": [_record(order("b1", 0), receives=2)]}, None)
    again = _logged(capsys)
    assert again[-1]["event_type"] == "order.duplicate_ignored" and again[-1]["receive_count"] == 2
    assert len(bucket.calls) == 1


def test_the_worker_fails_loudly_so_that_the_message_is_retried(
    worker: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    denied = AwsError(
        "AccessDeniedException",
        f"User: arn:aws:sts::{ACCOUNT}:assumed-role/faultgraph-lab-order-worker-role/x is not "
        f"authorized to perform: dynamodb:PutItem on resource: arn:aws:dynamodb:us-east-1:"
        f"{ACCOUNT}:table/faultgraph-lab-orders",
    )
    worker._clients.update(dynamodb=Recorder({"put_item": denied}), s3=Recorder())
    with pytest.raises(worker.ProcessingFailed, match="ACCESS_DENIED"):
        worker.handler({"Records": [_record(order("b1", 0))]}, None)
    failure = _logged(capsys)[-1]
    assert failure["error_code"] == "ACCESS_DENIED" and failure["retryable"] is False
    assert "dynamodb:PutItem" in failure["message"]

    for body in ("not json", {"order_id": "ord_x", "items": []}):
        with pytest.raises(worker.ProcessingFailed, match="INVALID_PAYLOAD"):
            worker.handler({"Records": [_record(body)]}, None)
    assert _logged(capsys)[-1]["error_code"] == "INVALID_PAYLOAD"

    worker._clients["dynamodb"] = Recorder({"put_item": AwsError("ThrottlingException")})
    with pytest.raises(worker.ProcessingFailed, match="DOWNSTREAM_UNAVAILABLE"):
        worker.handler({"Records": [_record(order("b1", 0))]}, None)


def test_a_failed_report_does_not_fail_a_completed_order(
    worker: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    worker._clients.update(dynamodb=Recorder(), s3=Recorder({"put_object": AwsError("SlowDown")}))
    worker.handler({"Records": [_record(order("b1", 0))]}, None)
    events = [r["event_type"] for r in _logged(capsys)]
    assert events == ["message.received", "report.write_failed", "order.completed"]


# Operator tools


def test_outputs_are_read_from_terraform_and_the_guard_refuses_other_accounts(
    tmp_path: Path,
) -> None:
    path = tmp_path / "lab-outputs.json"
    path.write_text(json.dumps({k: {"value": v} for k, v in OUTPUTS.model_dump().items()}), "utf-8")
    assert load_outputs(path) == OUTPUTS
    with pytest.raises(ConfigurationError):
        load_outputs(tmp_path / "missing.json")

    class Sts:
        def __init__(self, account: str) -> None:
            self.account = account

        def get_caller_identity(self) -> dict[str, str]:
            return {"Account": self.account}

    guard(Sts(ACCOUNT), "us-east-1", OUTPUTS)
    with pytest.raises(ConfigurationError, match="another account"):
        guard(Sts("999999999999"), "us-east-1", OUTPUTS)
    with pytest.raises(ConfigurationError, match="region"):
        guard(Sts(ACCOUNT), "eu-west-1", OUTPUTS)


def test_smoke_sends_a_bounded_batch() -> None:
    class Lambda:
        def __init__(self) -> None:
            self.sent: list[dict[str, Any]] = []

        def invoke(self, FunctionName: str, Payload: bytes) -> dict[str, Any]:
            body = json.loads(Payload)["order"]
            self.sent.append(body)
            answer = {"accepted": True, "order_id": body["order_id"]}
            return {"Payload": io.BytesIO(json.dumps(answer).encode())}

    class Table:
        def get_item(self, **kwargs: Any) -> dict[str, Any]:
            done = kwargs["Key"]["order_id"]["S"].endswith("000")
            return {"Item": {"status": {"S": "completed"}}} if done else {}

    function, queue = Lambda(), Recorder()
    waits: list[float] = []
    result = send_orders(function, queue, OUTPUTS, "b7", 3, invalid=2, sleep=waits.append)
    assert result.accepted == ("ord_b7_000", "ord_b7_001", "ord_b7_002")
    assert result.invalid_sent == 2 and len(queue.calls) == 2 and len(waits) == 5
    assert "schema_version" not in json.loads(queue.calls[0][1]["MessageBody"])
    assert completed_orders(Table(), OUTPUTS, result.accepted) == ["ord_b7_000"]
    with pytest.raises(ValueError, match="at most"):
        send_orders(function, queue, OUTPUTS, "b7", 5000)


def test_sanitise_keeps_the_meaning_and_drops_the_identifiers() -> None:
    names = OUTPUTS.physical_names
    text = (
        f"User: arn:aws:sts::{ACCOUNT}:assumed-role/faultgraph-lab-order-worker-role/abc is not "
        f"authorized to perform: dynamodb:PutItem on resource: arn:aws:dynamodb:us-east-1:"
        f"{ACCOUNT}:table/faultgraph-lab-orders because no identity-based policy allows it "
        "(request 0f8fad5b-d9cb-469f-a165-70867728950e from 10.1.2.3)"
    )
    assert sanitise(text, names) == (
        "User: order-worker-role is not authorized to perform: dynamodb:PutItem on resource: "
        "orders-table because no identity-based policy allows it "
        "(request [request-id] from [address])"
    )
    assert sanitise(f"arn:aws:kms:us-east-1:{ACCOUNT}:key/abc", names) == "[arn]"
    assert sanitise("paged oncall@example.com from 2001:db8::8a2e:370:7334", names) == (
        "paged [email] from [address]"
    )


class CloudWatch:
    def __init__(self, start: datetime) -> None:
        self.start = start
        self.queries: list[dict[str, Any]] = []

    def get_metric_data(self, **kwargs: Any) -> dict[str, Any]:
        self.queries = kwargs["MetricDataQueries"]
        results = []
        for query in self.queries:
            metric = query["MetricStat"]["Metric"]
            name = metric["MetricName"]
            stamps = [self.start + timedelta(minutes=m) for m in range(5)]
            values = [float(m) for m in range(5)]
            if name == "Duration":  # long fractions must not read as account ids
                values = [814.1392588518519 + m for m in range(5)]
            if name == "Errors":  # a metric with no data in the first two minutes
                stamps, values = stamps[2:], values[2:]
            results.append({"Id": query["Id"], "Timestamps": stamps, "Values": values})
        return {"MetricDataResults": results}


class Logs:
    def __init__(self, start: datetime) -> None:
        self.base = int(start.timestamp() * 1000)

    def filter_log_events(self, **kwargs: Any) -> dict[str, Any]:
        if kwargs["logGroupName"].endswith("order-api"):
            line = {"event_type": "order.accepted", "order_id": "ord_b1_000", "duration_ms": 12}
            return {"events": [{"timestamp": self.base + 5_000, "message": json.dumps(line)}]}
        if "nextToken" not in kwargs:
            failed = {
                "event_type": "order.processing_failed",
                "severity": "error",
                "order_id": "ord_b1_000",
                "correlation_id": "cor_b1_000",
                "error_code": "ACCESS_DENIED",
                "message": f"User: arn:aws:sts::{ACCOUNT}:assumed-role/faultgraph-lab-order-"
                f"worker-role/x is not authorized to perform: dynamodb:PutItem on resource: "
                f"arn:aws:dynamodb:us-east-1:{ACCOUNT}:table/faultgraph-lab-orders",
                "secret_field": "must not be exported",
                "version": "v2",
            }
            events = [
                {"timestamp": self.base + 70_000, "message": json.dumps(failed)},
                {"timestamp": self.base + 60_000, "message": "START RequestId: 0f8fad5b"},
            ]
            return {"events": events, "nextToken": "more"}
        timeout = (
            "2026-11-20T10:02:10Z 0f8fad5b-d9cb-469f-a165-70867728950e "
            "Task timed out after 3.00 seconds"
        )
        # The same invocation's REPORT line, and the REPORT line of another one: what the
        # python3.13 runtime wrote in the lab, where no "Task timed out" line appears.
        same = (
            "REPORT RequestId: 0f8fad5b-d9cb-469f-a165-70867728950e\tDuration: 3000.00 ms\t"
            "Billed Duration: 3000 ms\tMemory Size: 128 MB\tStatus: timeout\n"
        )
        other = same.replace("0f8fad5b", "1a2b3c4d").replace("3000.00", "2999.51")
        fine = "REPORT RequestId: 9f8fad5b-d9cb-469f-a165-70867728950e\tDuration: 210.11 ms\n"
        return {
            "events": [
                {"timestamp": self.base + 130_000, "message": timeout},
                {"timestamp": self.base + 130_001, "message": same},
                {"timestamp": self.base + 140_000, "message": other},
                {"timestamp": self.base + 150_000, "message": fine},
            ]
        }


class Functions:
    def __init__(self, modified: datetime) -> None:
        self.modified = modified

    def get_function_configuration(self, **kwargs: Any) -> dict[str, Any]:
        return {
            "LastModified": self.modified.strftime("%Y-%m-%dT%H:%M:%S.000+0000"),
            "Environment": {"Variables": {"WORKER_VERSION": "v2"}},
        }


def test_a_window_is_exported_as_a_replay_without_identifiers(tmp_path: Path) -> None:
    start = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
    end = start + timedelta(minutes=5)
    cloudwatch = CloudWatch(start)
    replay = collect(
        cloudwatch,
        Logs(start),
        Functions(start + timedelta(seconds=30)),
        OUTPUTS,
        start,
        end,
        "lab-access-denied",
        "Writes to the orders table are denied",
        "The worker's role lost its permission to write.",
        ("Deployed faultgraph-lab-order-worker v2 without dynamodb:PutItem",),
    )

    # Metrics: one point per minute at the end of the period; a gap stays a gap.
    dimensions = {q["MetricStat"]["Metric"]["Dimensions"][0]["Value"] for q in cloudwatch.queries}
    assert dimensions == {
        OUTPUTS.api_function,
        OUTPUTS.worker_function,
        OUTPUTS.order_queue_name,
        OUTPUTS.order_dlq_name,
    }
    errors = [p for p in replay.metrics if p.metric == "Errors"]
    assert [p.virtual_offset_ms for p in errors] == [60_000, 120_000, 180_000, 240_000, 300_000]
    assert [p.value for p in errors] == [None, None, 2.0, 3.0, 4.0]
    durations = [p.value for p in replay.metrics if p.metric == "Duration"]
    assert durations[0] == 814.139
    visible = [p for p in replay.metrics if p.resource_id == "order-dlq"]
    assert visible[0].statistic == "Maximum" and visible[0].value == 0.0

    # Events: ordered, platform noise dropped, the timeout kept, the deployment recorded.
    kinds = [(e.virtual_offset_ms, e.event_type, e.channel) for e in replay.events]
    assert kinds == [
        (5_000, "order.accepted", "log"),
        (30_000, "deployment.recorded", "deployment"),
        (70_000, "order.processing_failed", "log"),
        (130_000, "invocation.timed_out", "log"),
        (140_000, "invocation.timed_out", "log"),
    ]
    assert replay.events[4].payload["duration_ms"] == 2999
    failed = replay.events[2]
    assert failed.payload["message"] == (
        "User: order-worker-role is not authorized to perform: dynamodb:PutItem on resource: "
        "orders-table"
    )
    assert "secret_field" not in failed.payload and failed.correlation_id == "cor_b1_000"
    assert replay.events[3].payload["error_code"] == "TASK_TIMEOUT"
    assert replay.manifest.procedure == ("Deployed order-worker v2 without dynamodb:PutItem",)

    # What was written loads back, which means it passed the leak check.
    loaded = load_replay(write_replay(replay, tmp_path))
    assert loaded.manifest.origin == "aws" and loaded.manifest.metric_period_s == 60
    assert ACCOUNT not in (tmp_path / "lab-access-denied" / "events.jsonl").read_text("utf-8")


def test_a_window_that_cloudwatch_may_not_have_yet_is_refused() -> None:
    now = datetime.now(UTC)
    with pytest.raises(ConfigurationError, match="three minutes"):
        collect(None, None, None, OUTPUTS, now - timedelta(minutes=10), now, "x1", "t", "d")
    old = datetime(2026, 11, 20, 10, 0, tzinfo=UTC)
    with pytest.raises(ConfigurationError, match="two minutes"):
        collect(None, None, None, OUTPUTS, old, old + timedelta(seconds=60), "x1", "t", "d")


def test_leftovers_report_kinds_without_naming_the_account() -> None:
    prefix = "arn:aws"
    arns = (
        f"{prefix}:sqs:us-east-1:{ACCOUNT}:faultgraph-lab-order-queue",
        f"{prefix}:lambda:us-east-1:{ACCOUNT}:function:faultgraph-lab-order-api",
        f"{prefix}:dynamodb:us-east-1:{ACCOUNT}:table/faultgraph-lab-orders",
    )

    class Tagging:
        def get_resources(self, **kwargs: Any) -> dict[str, Any]:
            return {"ResourceTagMappingList": [{"ResourceARN": arn} for arn in arns]}

    assert tagged_resources(Tagging()) == ["dynamodb:table", "lambda:function", "sqs"]
