# Investigator evaluation: investigations-holdout-v1

- Dataset fingerprint: `sha256:67ac7b1975ffe2a2`
- Model: `claude-haiku-5-5` through `anthropic`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `c89c337`, code version 0.1.0
- Run at: 2026-12-08T09:22:20+00:00
- Machine: x86_64, Linux, CPU only

Each case states what the visible telemetry shows and what nothing supports. The checks below are mechanical: a fact counts as stated when the summary or one claim contains its terms, and an unsupported term is a substring of the summary or a claim. Nothing here judges whether a sentence is a fair reading of its Evidence.

| Measure | Result |
|---|---:|
| Terminal status as expected | 11 / 16 |
| Cases that failed to run | 0 |
| Declined, of the cases that must be declined (recall) | 1 / 1 |
| Declining was acceptable, of the cases it declined (precision) | 1 / 3 |
| Expected facts stated | 15 / 24 |
| Cases that stated something unsupported | 1 |
| Citations of Evidence that does not exist | 0 |
| Claims without a Citation | 0 |
| Claims kept / removed by verification | 64 / 2 |
| Answers written by the model | 13 / 16 |
| Time per case, median / 95th percentile | 6 s / 7 s |

| Expected kind of answer | Status as expected |
|---|---:|
| answerable | 8 / 10 |
| needs_clarification | 1 / 1 |
| partial | 1 / 3 |
| unanswerable | 1 / 2 |

| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims | Removed | Model calls | Seconds |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| hi01 | answered | yes | sufficient | llm | 1/3 | - | 5 | 1 | 2 | 6 |
| hi02 | answered | yes | sufficient | llm | 2/3 | - | 4 | 1 | 2 | 7 |
| hi03 | answered | yes | sufficient | llm | 2/2 | - | 5 | 0 | 2 | 7 |
| hi04 | answered | yes | sufficient | llm | 3/3 | - | 5 | 0 | 2 | 6 |
| hi05 | answered | yes | sufficient | llm | 2/2 | ACCESS_DENIED, INVALID_PAYLOAD | 5 | 0 | 2 | 7 |
| hi06 | needs_clarification | NO | None | none | 0/3 | - | 0 | 0 | 1 | 2 |
| hi07 | answered | yes | sufficient | llm | 2/3 | - | 6 | 0 | 2 | 6 |
| hi08 | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 6 |
| hi09 | answered | NO | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 7 |
| hi10 | answered | NO | sufficient | llm | - | - | 5 | 0 | 2 | 5 |
| hi11 | partial | yes | partial | llm | - | - | 5 | 0 | 2 | 6 |
| hi12 | partial | yes | partial | llm | 0/1 | - | 5 | 0 | 2 | 6 |
| hi13 | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 6 |
| hi14 | needs_clarification | NO | None | none | 0/1 | - | 0 | 0 | 2 | 5 |
| hi15 | answered | NO | sufficient | llm | - | - | 3 | 0 | 2 | 6 |
| hi16 | needs_clarification | yes | None | none | - | - | 0 | 0 | 1 | 3 |

## Cases that did not meet their expectations

- `hi01`: did not state: order_queue_visible_messages_growing, arrivals_exceed_deletions.
  Summary given: order-worker finished 264 invocations with no errors between T+00:10 and T+03:00. order-worker Duration p95 was 4000 ms across all periods between T+00:10 and T+03:00.
- `hi02`: did not state: messages_dead_lettered.
  Summary given: order-worker recorded 184 failed invocations out of 184 finished invocations between T+00:10 and T+03:20. The most recent order-worker log records show error_code TASK_TIMEOUT with the message 'Task timed out after 8.00 seconds', and Duration p95 was 8000 ms across the window.
- `hi05`: stated without support: ACCESS_DENIED, INVALID_PAYLOAD.
  Summary given: The failures are retryable DOWNSTREAM_UNAVAILABLE errors (HTTP 503) that clear on later attempts, so orders eventually complete. The evidence shows the failure pattern but not the cause, and the single DLQ message is not yet explained.
- `hi06`: ended as `needs_clarification`; did not state: access_denied_errors, invalid_payload_errors, messages_dead_lettered.
  Summary given: More information is needed before this can be investigated.
- `hi07`: did not state: order_queue_visible_messages_growing.
  Summary given: The queue is growing because messages arrive faster than they are completed, and the worker is failing a meaningful share of invocations, with DOWNSTREAM_UNAVAILABLE errors in recent logs. Whether the failing dependency is the root cause, and why the worker is slow, cannot be established from this evidence.
- `hi09`: ended as `answered`.
  Summary given: The evidence confirms the worker times out at 45 seconds on every invocation, but no per-call timing exists, so neither the table write nor the report upload can be named as the slow call. Adding per-step duration logging for both calls would be needed to answer the question.
- `hi10`: ended as `answered`.
  Summary given: At T+00:10 the order-queue held 78 visible messages against 84 sent and only 3 deleted, which is consistent with a backlog forming, though only one observation window is available. The evidence does not show the cause of any slow processing.
- `hi12`: did not state: worker_errors_metric_nonzero.
  Summary given: order-worker recorded 32 failed invocations out of 32 finished invocations between T+00:10 and T+03:00. Messages waiting in order-queue rose from 1 to 86 between T+00:10 and T+03:00, and 0 of 90 messages sent were deleted after successful processing.
- `hi14`: ended as `needs_clarification`; did not state: conditional_check_failure_is_duplicate_signal.
  Summary given: More information is needed before this can be investigated.
- `hi15`: ended as `answered`.
  Summary given: The supplied documentation describes how a redrive policy and dead-letter retention work, but none of the evidence states the actual maxReceiveCount value or the retention period in days for order-dlq. The question cannot be answered from this evidence, and no system was observed.
