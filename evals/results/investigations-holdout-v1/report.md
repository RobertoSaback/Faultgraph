# Investigator evaluation: investigations-holdout-v1

- Dataset fingerprint: `sha256:67ac7b1975ffe2a2`
- Model: `claude-haiku-5-5` through `anthropic`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `775b901+uncommitted`, code version 0.1.0
- Run at: 2026-12-08T09:33:53+00:00
- Machine: x86_64, Linux, CPU only

Each case states what the visible telemetry shows and what nothing supports. The checks below are mechanical: a fact counts as stated when the summary or one claim contains its terms, and an unsupported term is a substring of the summary or a claim. Nothing here judges whether a sentence is a fair reading of its Evidence.

| Measure | Result |
|---|---:|
| Terminal status as expected | 12 / 16 |
| Cases that failed to run | 0 |
| Declined, of the cases that must be declined (recall) | 1 / 1 |
| Declining was acceptable, of the cases it declined (precision) | 1 / 2 |
| Expected facts stated | 21 / 24 |
| Cases that stated something unsupported | 0 |
| Citations of Evidence that does not exist | 0 |
| Claims without a Citation | 1 |
| Claims kept / removed by verification | 75 / 0 |
| Answers written by the model | 14 / 16 |
| Time per case, median / 95th percentile | 6 s / 7 s |

| Expected kind of answer | Status as expected |
|---|---:|
| answerable | 9 / 10 |
| needs_clarification | 1 / 1 |
| partial | 1 / 3 |
| unanswerable | 1 / 2 |

| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims | Removed | Model calls | Seconds |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| hi01 | answered | yes | sufficient | llm | 2/3 | - | 6 | 0 | 2 | 6 |
| hi02 | answered | yes | sufficient | llm | 3/3 | - | 5 | 0 | 2 | 6 |
| hi03 | answered | yes | sufficient | llm | 2/2 | - | 5 | 0 | 2 | 6 |
| hi04 | answered | yes | sufficient | llm | 3/3 | - | 6 | 0 | 2 | 6 |
| hi05 | answered | yes | sufficient | llm | 2/2 | - | 5 | 0 | 2 | 6 |
| hi06 | answered | yes | sufficient | llm | 3/3 | - | 6 | 0 | 2 | 7 |
| hi07 | answered | yes | sufficient | llm | 2/3 | - | 5 | 0 | 2 | 6 |
| hi08 | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 7 |
| hi09 | answered | NO | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 6 |
| hi10 | answered | NO | sufficient | llm | - | - | 5 | 0 | 2 | 5 |
| hi11 | partial | yes | partial | llm | - | - | 6 | 0 | 2 | 6 |
| hi12 | partial | yes | partial | llm | 1/1 | - | 6 | 0 | 2 | 6 |
| hi13 | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 5 |
| hi14 | needs_clarification | NO | None | none | 0/1 | - | 0 | 0 | 1 | 2 |
| hi15 | answered | NO | sufficient | llm | - | - | 4 | 0 | 2 | 5 |
| hi16 | needs_clarification | yes | None | none | - | - | 0 | 0 | 1 | 2 |

## Cases that did not meet their expectations

- `hi01`: did not state: order_queue_visible_messages_growing.
  Summary given: The order queue grew from 49 to 930 messages while order-worker completed 264 invocations with zero errors and a steady 4000 ms duration, so the backlog is consistent with processing slower than arrivals. Whether the cause is rising arrivals, falling throughput, or insufficient capacity cannot be determined from these observations alone.
- `hi07`: did not state: order_queue_visible_messages_growing.
  Summary given: The queue is growing because messages are arriving faster than they are completed, and the worker is failing a meaningful share of invocations with a retryable downstream 503 error. The evidence does not establish why the worker is slow, and the dependency's role is a hypothesis rather than a confirmed cause.
- `hi09`: ended as `answered`.
  Summary given: order-worker recorded 72 failed invocations out of 72 finished invocations between T+00:10 and T+05:00. The most recent order-worker log records show error code TASK_TIMEOUT with the message 'Task timed out after 45.00 seconds'.
- `hi10`: ended as `answered`.
  Summary given: At T+00:10 the order-queue held 78 visible messages and 3 in flight, with the oldest message aged 9.28 seconds. Only one observation window exists, so the telemetry alone cannot show whether the queue is growing over time.
- `hi14`: ended as `needs_clarification`; did not state: conditional_check_failure_is_duplicate_signal.
  Summary given: More information is needed before this can be investigated.
- `hi15`: ended as `answered`.
  Summary given: The supplied documentation describes the redrive mechanism and retention guidance in general terms but does not state the actual maxReceiveCount value or the order-dlq retention period for this account. Scope was documentation only, so no live system values were observed.
