"""order-api: validates an order and enqueues it.

Invoked directly by the operator of the lab. There is no public endpoint.
Logs are one JSON object per line and carry no personal data.
"""

import json
import os
import time
from typing import Any

SCHEMA_VERSION = 1
_sqs: Any = None


def _queue() -> Any:
    global _sqs
    if _sqs is None:
        import boto3

        _sqs = boto3.client("sqs")
    return _sqs


def _log(event_type: str, severity: str = "info", **fields: Any) -> None:
    record = {"event_type": event_type, "severity": severity, "resource_id": "order-api"}
    print(json.dumps({**record, **fields}))


def problems(order: Any) -> list[str]:
    """Why a payload is not a valid order. Empty when it is valid."""
    if not isinstance(order, dict):
        return ["the payload is not an object"]
    found = []
    if order.get("schema_version") != SCHEMA_VERSION:
        found.append("schema_version must be 1")
    for field in ("order_id", "correlation_id", "created_at"):
        if not isinstance(order.get(field), str) or not order[field]:
            found.append(f"{field} is missing")
    items = order.get("items")
    if not isinstance(items, list) or not items:
        found.append("items must hold at least one item")
    else:
        for item in items:
            quantity = item.get("quantity") if isinstance(item, dict) else None
            if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity < 1:
                found.append("quantity must be a positive integer")
                break
    return found


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    started = time.monotonic()
    order = event.get("order")
    found = problems(order)
    if found:
        _log(
            "order.rejected",
            "warning",
            error_code="INVALID_PAYLOAD",
            message="; ".join(found),
            order_id=order.get("order_id") if isinstance(order, dict) else None,
        )
        return {"accepted": False, "problems": found}
    _queue().send_message(QueueUrl=os.environ["ORDER_QUEUE_URL"], MessageBody=json.dumps(order))
    _log(
        "order.accepted",
        order_id=order["order_id"],
        correlation_id=order["correlation_id"],
        duration_ms=int((time.monotonic() - started) * 1000),
    )
    return {"accepted": True, "order_id": order["order_id"]}
