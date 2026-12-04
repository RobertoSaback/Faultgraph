# Investigator evaluation: investigations-holdout-v1

- Dataset fingerprint: `sha256:67ac7b1975ffe2a2`
- Model: `qwen3:4b` through `ollama`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `c364874`, code version 0.1.0
- Run at: 2026-12-04T09:54:56+00:00
- Machine: x86_64, Linux, CPU only

Each case states what the visible telemetry shows and what nothing supports. The checks below are mechanical: a fact counts as stated when the summary or one claim contains its terms, and an unsupported term is a substring of the summary or a claim. Nothing here judges whether a sentence is a fair reading of its Evidence.

| Measure | Result |
|---|---:|
| Terminal status as expected | 11 / 16 |
| Cases that failed to run | 0 |
| Declined, of the cases that must be declined (recall) | 1 / 1 |
| Declining was acceptable, of the cases it declined (precision) | 1 / 3 |
| Expected facts stated | 16 / 24 |
| Cases that stated something unsupported | 0 |
| Citations of Evidence that does not exist | 0 |
| Claims without a Citation | 1 |
| Claims kept / removed by verification | 75 / 2 |
| Answers written by the model | 13 / 16 |
| Time per case, median / 95th percentile | 141 s / 169 s |

| Expected kind of answer | Status as expected |
|---|---:|
| answerable | 8 / 10 |
| needs_clarification | 1 / 1 |
| partial | 1 / 3 |
| unanswerable | 1 / 2 |

| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims | Removed | Model calls | Seconds |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| hi01 | answered | yes | sufficient | llm | 1/3 | - | 6 | 0 | 2 | 148 |
| hi02 | answered | yes | sufficient | llm | 2/3 | - | 8 | 0 | 2 | 168 |
| hi03 | answered | yes | sufficient | llm | 2/2 | - | 5 | 1 | 2 | 141 |
| hi04 | answered | yes | sufficient | llm | 2/3 | - | 6 | 0 | 2 | 167 |
| hi05 | answered | yes | sufficient | llm | 2/2 | - | 6 | 0 | 2 | 152 |
| hi06 | answered | yes | sufficient | llm | 3/3 | - | 6 | 0 | 2 | 164 |
| hi07 | answered | yes | sufficient | llm | 1/3 | - | 7 | 0 | 2 | 169 |
| hi08 | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 122 |
| hi09 | answered | NO | sufficient | llm | 1/1 | - | 5 | 1 | 2 | 156 |
| hi10 | answered | NO | sufficient | llm | - | - | 4 | 0 | 2 | 91 |
| hi11 | partial | yes | partial | llm | - | - | 4 | 0 | 2 | 112 |
| hi12 | partial | yes | partial | llm | 1/1 | - | 6 | 0 | 2 | 144 |
| hi13 | needs_clarification | NO | None | none | 0/1 | - | 0 | 0 | 1 | 30 |
| hi14 | needs_clarification | NO | None | none | 0/1 | - | 0 | 0 | 1 | 33 |
| hi15 | answered | NO | sufficient | llm | - | - | 6 | 0 | 2 | 103 |
| hi16 | needs_clarification | yes | None | none | - | - | 0 | 0 | 1 | 25 |

## Cases that did not meet their expectations

- `hi01`: did not state: order_queue_visible_messages_growing, arrivals_exceed_deletions.
  Summary given: The order queue backlog increased significantly from 49 to 930 messages between T+00:10 and T+03:00, while the order-worker processing rate remained steady at 264 successful invocations with no errors. The p95 processing duration peaked at 4000 ms, and the oldest message in the queue was 139.5 seconds old at T+03:00.
- `hi02`: did not state: worker_task_timeout.
  Summary given: The system has not completed orders since T+00:10 due to repeated timeouts in the order-worker function, resulting in messages accumulating in the queue and failing to process.
- `hi04`: did not state: refused_action_and_resource.
  Summary given: The order-worker is failing with ACCESS_DENIED errors on DynamoDB PutItem operations for the orders table, causing 210 failed invocations with a p95 duration of 100ms. The order-queue shows no messages waiting and 120 messages processed without deletion, with 60 messages in the DLQ at T+02:00.
- `hi07`: did not state: order_queue_visible_messages_growing, arrivals_exceed_deletions.
  Summary given: The queue is growing rapidly due to a high failure rate in the order worker, with 37 failures out of 124 invocations. The p95 duration peaked at 6000 ms, and the oldest message in the queue is 159.8 seconds old.
- `hi09`: ended as `answered`.
  Summary given: The order-worker's p95 duration peaked at 45000 ms between T+00:10 and T+05:00. 50 of the 50 most recent order-worker log records are failures with error code TASK_TIMEOUT.
- `hi10`: ended as `answered`.
  Summary given: The order-queue had 78 messages visible and 3 in flight at T+00:10. It received 84 messages and deleted 3 after processing between T+00:10 and T+00:10.
- `hi13`: ended as `needs_clarification`; did not state: visibility_timeout_six_times_function_timeout.
  Summary given: More information is needed before this can be investigated.
- `hi14`: ended as `needs_clarification`; did not state: conditional_check_failure_is_duplicate_signal.
  Summary given: More information is needed before this can be investigated.
- `hi15`: ended as `answered`.
  Summary given: The evidence does not specify the exact value of maxReceiveCount or the retention period for order-dlq. The documentation describes the behavior of the dead-letter queue but does not provide numerical values for these parameters.
