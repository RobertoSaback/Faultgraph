# Runbook: duplicate deliveries and idempotency

## Scope

Use this runbook when the same order appears to be processed more than once.

## Architecture assumptions

`order-queue` is a Standard queue, which delivers each message at least once. `order-worker` uses `order_id` as its idempotency key and records completion in `orders-table` with a conditional write.

## Redelivery is normal

A Standard queue can deliver the same message more than once. It also delivers a message again whenever an attempt does not delete it before the visibility timeout ends. Seeing two processing attempts for one `order_id` is expected behaviour. It is not, by itself, a defect.

## Symptoms

- Two or more `message.received` events share one `order_id`.
- The count of processing attempts is higher than the count of accepted orders.

## Evidence required

The question is not whether a message was delivered twice. It is whether the order was **completed** twice. Check:

- how many `order.completed` events exist for the `order_id`, and
- whether `orders-table` holds exactly one record for it.

One completion with several attempts means idempotency worked. Two completions for one order means it failed.

## How the worker stays idempotent

The worker writes the completed state only if the order is not already completed. In DynamoDB this is a conditional write. When a duplicate arrives, the condition is false, the write is rejected with `ConditionalCheckFailedException`, and the worker treats the message as already done and deletes it.

That exception is a success signal for a duplicate. It must not be counted as a processing failure.

## Reports

The report in `reports-bucket` is written under a key derived from `order_id`. Writing it again replaces the same object, so a duplicate attempt cannot create a second report.

## Partial batch responses

When a function receives several messages in one batch and one fails, the default behaviour returns the whole batch to the queue, and the messages that succeeded are processed again. With `ReportBatchItemFailures` enabled, the function returns only the identifiers of the failed messages, and only those are retried. This reduces repeated work; it does not replace idempotency.

## Read-only diagnostic queries

- The timeline of events for the affected `correlation_id`.
- Logs of `order-worker` filtered by the `order_id`.
- The current state of the order in `orders-table`.

## Human remediation

- If the order completed once, nothing needs fixing.
- If the order completed twice, the conditional write is missing or keyed on the wrong attribute. That is a code defect in the worker.
- If redeliveries are frequent, compare the visibility timeout with the time an attempt takes. A visibility timeout shorter than the processing time causes a redelivery on every slow attempt.

## Verification

For a sample of orders, the number of `order.completed` events equals one per order, whatever the number of attempts.
