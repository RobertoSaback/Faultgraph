# Runbook: dead-letter queue recovery

## Scope

Use this runbook when messages appear in `order-dlq`. It covers why messages arrive there and how an operator returns them to `order-queue`.

## Architecture assumptions

`order-queue` has a redrive policy that names `order-dlq` as its dead-letter queue and sets `maxReceiveCount`. Each time a message is received and not deleted, its receive count goes up. When the count exceeds `maxReceiveCount`, SQS moves the message to `order-dlq` instead of delivering it again.

## Symptoms

- The visible-message count on `order-dlq` is above zero.
- `message.dead_lettered` events appear in the timeline.
- Some orders never leave the `processing` or `accepted` state.

## Evidence required

To explain why a message was dead-lettered, find the processing attempts for its `order_id` and read their error codes. The dead-letter queue shows that the attempts ran out. It does not show what went wrong in them.

## Reading the failures

- **Every attempt failed the same way.** The failure is persistent. Sending the message back without a fix repeats it.
- **The attempts failed in different ways.** Several problems overlap. Treat each separately.
- **No failed attempt is on record.** The logs for that window are missing or the message was received and never acknowledged. The cause cannot be confirmed from the available data.

## Retryable and non-retryable failures

A temporary failure, such as a dependency that was briefly unavailable, can succeed on a later attempt. An invalid payload cannot: it will fail every time it is retried. Redriving non-retryable messages only sends them around the loop again.

## Read-only diagnostic queries

- Visible messages on `order-dlq` over time.
- The timeline of events for an affected `correlation_id`.
- Logs of `order-worker` filtered by the `order_id` of a dead-lettered message.

## Human remediation

1. Identify the failure from the attempts.
2. Fix it, or decide that the messages should be discarded.
3. Redrive the messages from `order-dlq` to `order-queue`. SQS provides a dead-letter queue redrive that moves messages back to their source queue.
4. Watch the first redriven messages complete before redriving the rest.

Redrive is safe only because `order-worker` is idempotent. An order that was in fact completed before its message was dead-lettered is not processed twice.

## Retention

A message in a Standard dead-letter queue keeps its original enqueue time, so the time it spent in `order-queue` counts against the retention period of `order-dlq`. The retention period of the dead-letter queue should be longer than that of the source queue, or messages can expire before anyone inspects them.

## Verification

The visible-message count on `order-dlq` returns to zero, the redriven orders reach `completed`, and no new `message.dead_lettered` events appear.
