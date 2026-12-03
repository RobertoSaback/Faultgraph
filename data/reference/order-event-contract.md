# Order and event contracts

## Order message

An order message is a small JSON document. It never contains personal data.

```json
{
  "schema_version": 1,
  "order_id": "ord_018",
  "correlation_id": "cor_018",
  "created_at": "2026-12-03T15:00:00Z",
  "items": [{"sku": "demo-sku-01", "quantity": 2}]
}
```

| Field | Rule |
|---|---|
| `schema_version` | Integer. The only accepted value is `1`. |
| `order_id` | Unique per order. It is the idempotency key for processing. |
| `correlation_id` | Follows the order through every log line and event. |
| `created_at` | UTC timestamp with a timezone designator. |
| `items` | At least one item. `quantity` is a positive integer. |

## Validation failures

A payload that breaks the schema is rejected by `order-api` and never enqueued. If an invalid message reaches `order-worker` anyway, the worker logs `error_code: INVALID_PAYLOAD`. Retrying an invalid payload cannot succeed, so the failure is not retryable and the message ends in `order-dlq`.

## Event envelope

Every event shares one envelope.

| Field | Meaning |
|---|---|
| `event_id` | Unique identifier of the event. |
| `event_type` | What happened, for example `order.completed`. |
| `resource_id` | The component that produced the event. |
| `data_mode` | `simulated`, `replay` or `real`. |
| `event_time` | When the event happened. |
| `observed_at` | When the event was collected. |
| `correlation_id` | The order the event belongs to, when there is one. |
| `severity` | `info`, `warning` or `error`. |
| `payload` | Event-specific fields. |

## Event types

| Event type | Emitted when |
|---|---|
| `order.accepted` | `order-api` validated an order |
| `order.enqueued` | The order message was written to `order-queue` |
| `message.received` | `order-worker` received a message |
| `order.completed` | The order reached the `completed` state |
| `order.processing_failed` | A processing attempt ended in an error |
| `message.visible_again` | A message returned to the queue after its visibility timeout |
| `message.dead_lettered` | A message moved to `order-dlq` |
| `deployment.recorded` | A new version of a component was deployed |

## Error codes

| Code | Meaning | Retryable |
|---|---|---|
| `TASK_TIMEOUT` | The invocation reached the function timeout | Yes |
| `INVALID_PAYLOAD` | The message does not match the order schema | No |
| `ACCESS_DENIED` | A call was rejected for lack of permission | No, until the permission changes |
| `DOWNSTREAM_UNAVAILABLE` | A dependency answered with a temporary failure | Yes |

## Attempts are not orders

`message.received` counts processing attempts. `order.completed` counts orders. One order that needed three attempts produces three `message.received` events and one `order.completed` event. Dividing errors by orders, or attempts by orders, mixes two different units.
