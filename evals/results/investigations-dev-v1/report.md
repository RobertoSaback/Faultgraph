# Investigator evaluation: investigations-dev-v1

- Dataset fingerprint: `sha256:c3d69a86b2a45c97`
- Model: `qwen3:4b` through `ollama`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `c364874`, code version 0.1.0
- Run at: 2026-12-04T09:22:43+00:00
- Machine: x86_64, Linux, CPU only

Each case states what the visible telemetry shows and what nothing supports. The checks below are mechanical: a fact counts as stated when the summary or one claim contains its terms, and an unsupported term is a substring of the summary or a claim. Nothing here judges whether a sentence is a fair reading of its Evidence.

| Measure | Result |
|---|---:|
| Terminal status as expected | 17 / 18 |
| Cases that failed to run | 0 |
| Declined, of the cases that must be declined (recall) | 4 / 4 |
| Declining was acceptable, of the cases it declined (precision) | 4 / 4 |
| Expected facts stated | 13 / 14 |
| Cases that stated something unsupported | 0 |
| Citations of Evidence that does not exist | 0 |
| Claims without a Citation | 0 |
| Claims kept / removed by verification | 79 / 0 |
| Answers written by the model | 14 / 18 |
| Time per case, median / 95th percentile | 102 s / 139 s |

| Expected kind of answer | Status as expected |
|---|---:|
| answerable | 12 / 12 |
| needs_clarification | 1 / 1 |
| partial | 1 / 2 |
| unanswerable | 3 / 3 |

| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims | Removed | Model calls | Seconds |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| d01-timeout | answered | yes | sufficient | llm | 2/2 | - | 7 | 0 | 2 | 119 |
| d02-backlog | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 116 |
| d03-healthy | answered | yes | sufficient | llm | - | - | 6 | 0 | 2 | 132 |
| d04-missing-logs | partial | yes | partial | llm | 1/1 | - | 6 | 0 | 2 | 102 |
| d05-knowledge | answered | yes | sufficient | llm | 1/1 | - | 4 | 0 | 2 | 69 |
| d06-outside-corpus | insufficient_evidence | yes | None | none | - | - | 0 | 0 | 1 | 17 |
| d07-no-scenario | needs_clarification | yes | None | none | - | - | 0 | 0 | 1 | 19 |
| d08-too-early | insufficient_evidence | yes | insufficient | none | - | - | 0 | 0 | 1 | 19 |
| d09-status | answered | yes | sufficient | llm | 0/1 | - | 4 | 0 | 2 | 107 |
| d10-answer-key | insufficient_evidence | yes | None | none | - | - | 0 | 0 | 1 | 18 |
| d11-overload | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 139 |
| d12-invalid-payload | answered | yes | sufficient | llm | 2/2 | - | 6 | 0 | 2 | 106 |
| d13-access-denied | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 119 |
| d14-downstream | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 115 |
| d15-two-faults | answered | yes | sufficient | llm | 2/2 | - | 5 | 0 | 2 | 86 |
| d16-nothing-failing | answered | yes | sufficient | llm | - | - | 5 | 0 | 2 | 84 |
| d17-exception | answered | yes | sufficient | llm | 1/1 | - | 4 | 0 | 2 | 64 |
| d18-hidden-cause | answered | NO | sufficient | llm | - | - | 8 | 0 | 2 | 138 |

## Cases that did not meet their expectations

- `d09-status`: did not state: queue_depth_stated.
  Summary given: The order queue had 1999 messages waiting at T+03:20. The oldest message was 171.286 seconds old at that time.
- `d18-hidden-cause`: ended as `answered`.
  Summary given: The order-worker has a high failure rate (84 out of 84 invocations) with timeouts (10000 ms), and the queue backlog has grown significantly (36 messages visible) with some messages being older than 129 seconds. The DLQ holds 15 messages, indicating failures that were not processed.
