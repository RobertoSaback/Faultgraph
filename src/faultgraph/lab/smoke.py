"""Sends a small, bounded number of synthetic orders to the lab."""

import json
import time
from datetime import UTC, datetime
from typing import Any

from faultgraph.domain.models import StrictModel
from faultgraph.lab.outputs import LabOutputs

MAX_ORDERS = 200  # the lab is exercised with few messages, never with load


class SmokeResult(StrictModel):
    batch: str
    accepted: tuple[str, ...]
    rejected: int
    invalid_sent: int
    started_at: str
    finished_at: str


def order(batch: str, number: int) -> dict[str, Any]:
    """A synthetic order. Its identifiers say nothing about anyone."""
    return {
        "schema_version": 1,
        "order_id": f"ord_{batch}_{number:03d}",
        "correlation_id": f"cor_{batch}_{number:03d}",
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "items": [{"sku": "demo-sku-01", "quantity": 1 + number % 3}],
    }


def send_orders(
    lambda_client: Any,
    sqs_client: Any,
    outputs: LabOutputs,
    batch: str,
    count: int,
    invalid: int = 0,
    interval_s: float = 1.0,
    sleep: Any = time.sleep,
) -> SmokeResult:
    """Invoke order-api `count` times, and put `invalid` malformed messages on the queue.

    order-api rejects an invalid order, so a malformed message can only reach the worker
    if it is written to the queue directly. That is what `invalid` does.
    """
    if not 0 <= count <= MAX_ORDERS or not 0 <= invalid <= MAX_ORDERS:
        raise ValueError(f"at most {MAX_ORDERS} orders per batch")
    started = datetime.now(UTC).isoformat(timespec="seconds")
    accepted: list[str] = []
    rejected = 0
    for number in range(count):
        response = lambda_client.invoke(
            FunctionName=outputs.api_function,
            Payload=json.dumps({"order": order(batch, number)}).encode(),
        )
        body = json.loads(response["Payload"].read())
        if isinstance(body, dict) and body.get("accepted"):
            accepted.append(body["order_id"])
        else:
            rejected += 1
        if interval_s:
            sleep(interval_s)
    for number in range(invalid):
        malformed = {"order_id": f"ord_{batch}_bad{number:03d}", "items": []}
        sqs_client.send_message(QueueUrl=outputs.order_queue_url, MessageBody=json.dumps(malformed))
        if interval_s:
            sleep(interval_s)
    return SmokeResult(
        batch=batch,
        accepted=tuple(accepted),
        rejected=rejected,
        invalid_sent=invalid,
        started_at=started,
        finished_at=datetime.now(UTC).isoformat(timespec="seconds"),
    )


def completed_orders(dynamodb: Any, outputs: LabOutputs, order_ids: tuple[str, ...]) -> list[str]:
    """Which of the orders have a completed record in the table."""
    done = []
    for order_id in order_ids:
        item = dynamodb.get_item(
            TableName=outputs.orders_table, Key={"order_id": {"S": order_id}}, ConsistentRead=True
        ).get("Item")
        if item and item.get("status", {}).get("S") == "completed":
            done.append(order_id)
    return done
