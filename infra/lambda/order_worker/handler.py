"""order-worker: processes one order per message.

The completed state is written to the orders table with a conditional write, so a
redelivered message cannot complete an order twice. The report in the bucket is derived
data under a key built from the order identifier.

Failures are raised, so the message returns to the queue and, after the redrive policy's
receive count, moves to the dead-letter queue. Logs are one JSON object per line.
"""

import json
import os
import time
from typing import Any

SCHEMA_VERSION = 1
_clients: dict[str, Any] = {}


def _client(name: str) -> Any:
    if name not in _clients:
        import boto3

        _clients[name] = boto3.client(name)
    return _clients[name]


def _log(event_type: str, severity: str = "info", **fields: Any) -> None:
    record = {
        "event_type": event_type,
        "severity": severity,
        "resource_id": "order-worker",
        "version": os.environ.get("WORKER_VERSION", "unknown"),
    }
    print(json.dumps({**record, **fields}))


def _valid(order: Any) -> bool:
    if not isinstance(order, dict) or order.get("schema_version") != SCHEMA_VERSION:
        return False
    if not all(isinstance(order.get(f), str) and order[f] for f in ("order_id", "correlation_id")):
        return False
    items = order.get("items")
    return isinstance(items, list) and bool(items)


def _error_code(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    code = response.get("Error", {}).get("Code", "") if isinstance(response, dict) else ""
    return str(code)


class ProcessingFailed(Exception):
    """Raised so that Lambda reports the invocation as failed and SQS redelivers."""


def process(record: dict[str, Any]) -> None:
    started = time.monotonic()
    receive_count = int(record.get("attributes", {}).get("ApproximateReceiveCount", "1"))
    try:
        order = json.loads(record["body"])
    except ValueError:
        order = None

    def failed(error_code: str, message: str, retryable: bool) -> ProcessingFailed:
        _log(
            "order.processing_failed",
            "error",
            order_id=order.get("order_id") if isinstance(order, dict) else None,
            correlation_id=order.get("correlation_id") if isinstance(order, dict) else None,
            error_code=error_code,
            message=message,
            retryable=retryable,
            receive_count=receive_count,
            duration_ms=int((time.monotonic() - started) * 1000),
        )
        return ProcessingFailed(error_code)

    if not _valid(order):
        raise failed("INVALID_PAYLOAD", "Order payload does not match schema version 1", False)
    order_id = order["order_id"]
    _log(
        "message.received",
        order_id=order_id,
        correlation_id=order["correlation_id"],
        receive_count=receive_count,
    )

    # The work itself. In the lab its length is a setting, so a timeout can be provoked
    # with a handful of messages instead of with load.
    time.sleep(float(os.environ.get("WORK_SECONDS", "0")))

    try:
        _client("dynamodb").put_item(
            TableName=os.environ["ORDERS_TABLE"],
            Item={
                "order_id": {"S": order_id},
                "status": {"S": "completed"},
                "correlation_id": {"S": order["correlation_id"]},
                "completed_at": {"N": str(int(time.time()))},
            },
            ConditionExpression="attribute_not_exists(order_id)",
        )
    except Exception as exc:
        code = _error_code(exc)
        if code == "ConditionalCheckFailedException":
            # A duplicate delivery of an order that is already completed: a success.
            _log(
                "order.duplicate_ignored",
                order_id=order_id,
                correlation_id=order["correlation_id"],
                receive_count=receive_count,
            )
            return
        if code in {"AccessDeniedException", "AccessDenied"}:
            raise failed("ACCESS_DENIED", str(exc), False) from exc
        raise failed("DOWNSTREAM_UNAVAILABLE", f"{code or type(exc).__name__}", True) from exc

    try:
        _client("s3").put_object(
            Bucket=os.environ["REPORTS_BUCKET"],
            Key=f"reports/{order_id}.json",
            Body=json.dumps({"order_id": order_id, "items": len(order["items"])}).encode(),
            ContentType="application/json",
        )
    except Exception as exc:
        # The order is completed; its report is missing until it is reconciled.
        _log(
            "report.write_failed",
            "warning",
            order_id=order_id,
            correlation_id=order["correlation_id"],
            error_code=_error_code(exc) or type(exc).__name__,
        )

    _log(
        "order.completed",
        order_id=order_id,
        correlation_id=order["correlation_id"],
        receive_count=receive_count,
        duration_ms=int((time.monotonic() - started) * 1000),
    )


def handler(event: dict[str, Any], context: Any) -> None:
    for record in event.get("Records", []):
        process(record)
