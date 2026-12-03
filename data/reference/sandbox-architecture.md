# Cloud Sandbox architecture

## Purpose

The Cloud Sandbox is a fictional order-processing backend. It exists to produce operational telemetry that can be observed and investigated. It has no storefront, no checkout, no payments and no personal data.

## Components

| Resource ID | Service | Role |
|---|---|---|
| `order-api` | API Gateway and Lambda | Validates an incoming order and enqueues it |
| `order-queue` | SQS Standard queue | Holds orders waiting to be processed |
| `order-dlq` | SQS Standard queue | Receives messages that repeatedly failed |
| `order-worker` | Lambda | Processes one order per message |
| `orders-table` | DynamoDB | Stores the state of each order |
| `reports-bucket` | S3 | Stores an optional report per completed order |

## Order flow

1. A bounded generator sends a synthetic order to `order-api`.
2. `order-api` validates the payload against the order schema. A valid order is written to `order-queue` and acknowledged as `accepted`.
3. The Lambda event source mapping polls `order-queue` and invokes `order-worker`.
4. `order-worker` marks the order `processing`, performs the work, then writes `completed` to `orders-table` with a conditional write.
5. When reporting is enabled, `order-worker` writes a report to `reports-bucket` under a key derived from the order identifier.
6. A message that is received more times than the redrive policy allows moves to `order-dlq`.

## Order states

An order is in exactly one state: `accepted`, `processing`, `completed` or `failed`. `completed` and `failed` are terminal. A redelivered message never moves a `completed` order back to `processing`.

## Delivery guarantees

`order-queue` is a Standard queue. Delivery is at least once and ordering is best effort. The same message can therefore reach `order-worker` more than once, and two orders can be processed in a different order than they were accepted. Correctness depends on the worker being idempotent, not on the queue.

## Consistency between the table and the bucket

`orders-table` is the source of truth for order state. The report in `reports-bucket` is derived data. The two writes are not atomic: a worker can fail after the table write and before the report write. In that case the order is `completed` and its report is missing until reconciliation writes it.

## Telemetry

Every component writes structured JSON logs that carry `order_id`, `correlation_id`, `error_code` when applicable and `duration_ms`. Metrics come from the services themselves: invocations, errors, throttles and duration for the functions, and visible messages, in-flight messages and the age of the oldest message for the queues.

Queue metrics are approximate. A missing data point means no data was reported; it does not mean zero.

## Limits of the simulated Sandbox

The simulated Sandbox models one order per invocation. It does not model batching, partial batch responses, cold starts, throttling or the scaling behaviour of the event source mapping. Conclusions drawn from simulated telemetry describe the model, not AWS itself.
