# Runbook: order worker timeouts

## Scope

Use this runbook when invocations of `order-worker` end because they reach the function timeout. It covers how to confirm the timeout and what the timeout does and does not explain.

## Architecture assumptions

`order-worker` is a Lambda function invoked by the SQS event source mapping on `order-queue`. The function has a configured timeout. When an invocation reaches it, Lambda stops the invocation, the message is not deleted, and it becomes visible again after the queue's visibility timeout.

## Symptoms

- The `Errors` metric of `order-worker` rises while `Invocations` stays steady or rises.
- `Duration` sits at or just under the configured timeout.
- Visible messages and the age of the oldest message on `order-queue` grow.
- The same `order_id` appears in several processing attempts.

## Evidence required

To state that the worker is timing out, both of these are needed:

1. A log record of the timeout for `order-worker` inside the window under investigation. Lambda writes a line of the form `Task timed out after 30.00 seconds`. In structured logs the same event carries `error_code: TASK_TIMEOUT`.
2. Duration measurements for the same window that reach the configured timeout.

A rising error count alone does not establish a timeout. Errors have many causes.

## Alternative explanations

- **Errors that are not timeouts.** Validation failures and permission errors also raise `Errors`. Their duration is short.
- **Throttling.** A throttled invocation never starts. It raises `Throttles`, not `Duration`.
- **A slow start.** A long first invocation after a deployment can come close to the timeout without a recurring problem.

## What a timeout does not tell you

A timeout shows that the function ran out of time. It does not show why. The slow step can be a dependency, a large payload, an undersized memory setting or a defect. Naming the slow step requires timing data for that step, such as a log line that records how long each call took. Without it, the cause of the slowness is unknown.

## Read-only diagnostic queries

- `Errors`, `Invocations`, `Duration` and `Throttles` for `order-worker`, summed or averaged over one-minute periods.
- Recent logs of `order-worker` filtered by `error_code`.
- Visible messages, in-flight messages and oldest message age for `order-queue`.
- Deployments of `order-worker` in the hours before the first timeout.

## Human remediation

These are options for an operator to weigh. None is applied automatically.

- **Find and fix the slow step.** This is the only option that removes the cause.
- **Raise the function timeout.** This helps only when the work legitimately needs more time. It hides a hung dependency instead of fixing it, and each invocation then holds a concurrency slot for longer.
- **Check the visibility timeout.** AWS recommends setting the queue's visibility timeout to at least six times the function timeout. If the function timeout is raised, review the visibility timeout too.

## Verification

After a change, compare a window of the same length before and after. The timeout log lines should stop, `Duration` should fall below the timeout, and the age of the oldest message should start to fall. A recommendation that was made is not a fix that was observed.
