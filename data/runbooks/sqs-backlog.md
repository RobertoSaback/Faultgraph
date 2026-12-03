# Runbook: order queue backlog

## Scope

Use this runbook when `order-queue` accumulates messages faster than `order-worker` removes them.

## Architecture assumptions

`order-api` writes one message per accepted order to `order-queue`. `order-worker` processes one order per invocation, with a bounded number of concurrent invocations.

## Symptoms

- The number of visible messages on `order-queue` rises across several consecutive periods.
- The age of the oldest message rises steadily.
- Orders stay in `accepted` for longer than usual before reaching `processing`.

## Evidence required

A backlog is a trend, not a number. To state that the queue is growing, a series of visible-message counts over a window is needed, with the later points higher than the earlier ones. One large value shows a queue that is full at that instant; it does not show growth.

To state why it is growing, compare for the same window:

- messages sent to the queue per minute, and
- messages deleted from the queue per minute, which is the rate of successful processing.

## The three causes of a backlog

A queue grows for one of three reasons, and they call for different actions.

1. **Arrivals rose.** Messages sent per minute went up while the processing rate held steady.
2. **Throughput fell.** Arrivals held steady while successful processing dropped. Failures, timeouts and throttling all reduce throughput.
3. **Capacity is simply too low.** Both rates are steady, and arrivals have always exceeded what the workers can process.

## Estimating capacity

With one order per invocation, the highest steady throughput is approximately:

```text
orders per minute = concurrent workers x 60 / seconds per order
```

Five workers that each take three seconds can complete about 100 orders per minute. If 700 orders arrive per minute, the queue grows by roughly 600 per minute.

This is an estimate. It ignores retries, messages in flight and failures, and it must not be reported as a measurement. The measured rates above are the evidence; the formula only explains them.

## Alternative explanations

- **Failures, not capacity.** If `Errors` on `order-worker` is high, messages are being retried rather than completed. See the timeout and dead-letter queue runbooks.
- **Throttling.** A rising `Throttles` metric means invocations were refused, which lowers throughput without any error inside the function.
- **A single spike.** A burst that is already draining is not a backlog. Check whether the oldest message age is falling.

## Read-only diagnostic queries

- Visible messages, in-flight messages and oldest message age for `order-queue`.
- Messages sent and messages deleted per minute for `order-queue`.
- `Invocations`, `Errors`, `Throttles`, `Duration` and concurrent executions for `order-worker`.

## Human remediation

- **Raise worker concurrency** when capacity is the limit and the downstream systems can take the extra load.
- **Fix the failures** when throughput fell because attempts are failing. More concurrency on a failing worker only fails faster.
- **Reduce arrivals** at the source when the load is unexpected.

## Verification

The oldest message age should fall and the visible-message count should trend down over a window as long as the one that showed the growth.
