# Runbook: access denied on the orders table

## Scope

Use this runbook when `order-worker` fails because a call to `orders-table` is rejected for lack of permission.

## Architecture assumptions

`order-worker` runs with an execution role. The role's policies decide which DynamoDB actions the function may perform on `orders-table`. The function has no other credentials.

## Symptoms

- `Errors` on `order-worker` rises and `Duration` stays short, because the call is rejected quickly.
- Orders stop reaching `completed`.
- Messages are retried and eventually reach `order-dlq`.

## Evidence required

A log record of the denial is required. An access-denied error from AWS names three things:

```text
User: <principal ARN> is not authorized to perform: dynamodb:PutItem on resource: <table ARN>
```

- the **principal** that made the call,
- the **action** that was refused, and
- the **resource** it was refused on.

In structured logs the same event carries `error_code: ACCESS_DENIED`. Report the action and the resource exactly as the log states them.

## What the error does not tell you

The error names what was refused. It does not always say which policy statement refused it. A call can be denied because no statement allows it, or because a statement explicitly denies it, and the fix differs. Do not quote a policy statement unless the policy itself was read.

## Alternative explanations

- **A conditional write that failed.** `ConditionalCheckFailedException` is not a permission error. It means the write's condition was false, which is the expected result when a duplicate message is processed.
- **Throttling.** A throughput-exceeded error is a capacity limit, not a permission problem.
- **The wrong resource.** A function configured with the wrong table name is denied on a table it was never meant to reach.

## Read-only diagnostic queries

- Logs of `order-worker` filtered by `error_code: ACCESS_DENIED`.
- Deployments and configuration changes of `order-worker` before the first denial.
- `Errors` and `Duration` for `order-worker`.

## Human remediation

A person with authority over IAM reviews the execution role of `order-worker` and grants the missing action on `orders-table` only. Permissions are never changed automatically, and the investigator never changes them.

Grant the narrowest permission that works: the specific action on the specific table, not every DynamoDB action on every resource.

## Verification

The access-denied log lines stop, orders reach `completed` again, and messages already in `order-dlq` are handled with the dead-letter queue runbook.
