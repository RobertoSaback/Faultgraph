# Investigator evaluation: investigations-dev-v1

- Dataset fingerprint: `sha256:c3d69a86b2a45c97`
- Model: `claude-haiku-5-5` through `anthropic`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `775b901+uncommitted`, code version 0.1.0
- Run at: 2026-12-08T09:31:48+00:00
- Machine: x86_64, Linux, CPU only

Each case states what the visible telemetry shows and what nothing supports. The checks below are mechanical: a fact counts as stated when the summary or one claim contains its terms, and an unsupported term is a substring of the summary or a claim. Nothing here judges whether a sentence is a fair reading of its Evidence.

| Measure | Result |
|---|---:|
| Terminal status as expected | 17 / 18 |
| Cases that failed to run | 0 |
| Declined, of the cases that must be declined (recall) | 4 / 4 |
| Declining was acceptable, of the cases it declined (precision) | 4 / 4 |
| Expected facts stated | 14 / 14 |
| Cases that stated something unsupported | 0 |
| Citations of Evidence that does not exist | 0 |
| Claims without a Citation | 1 |
| Claims kept / removed by verification | 76 / 1 |
| Answers written by the model | 14 / 18 |
| Time per case, median / 95th percentile | 6 s / 6 s |

| Expected kind of answer | Status as expected |
|---|---:|
| answerable | 12 / 12 |
| needs_clarification | 1 / 1 |
| partial | 1 / 2 |
| unanswerable | 3 / 3 |

| Case | Status | As expected | Gate | Written by | Facts | Unsupported | Claims | Removed | Model calls | Seconds |
|---|---|---|---|---|---:|---|---:|---:|---:|---:|
| d01-timeout | answered | yes | sufficient | llm | 2/2 | - | 6 | 0 | 2 | 6 |
| d02-backlog | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 6 |
| d03-healthy | answered | yes | sufficient | llm | - | - | 5 | 0 | 2 | 6 |
| d04-missing-logs | partial | yes | partial | llm | 1/1 | - | 6 | 0 | 2 | 6 |
| d05-knowledge | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 5 |
| d06-outside-corpus | insufficient_evidence | yes | None | none | - | - | 0 | 0 | 1 | 2 |
| d07-no-scenario | needs_clarification | yes | None | none | - | - | 0 | 0 | 1 | 2 |
| d08-too-early | insufficient_evidence | yes | insufficient | none | - | - | 0 | 0 | 1 | 2 |
| d09-status | answered | yes | sufficient | llm | 1/1 | - | 6 | 0 | 2 | 5 |
| d10-answer-key | insufficient_evidence | yes | None | none | - | - | 0 | 0 | 1 | 2 |
| d11-overload | answered | yes | sufficient | llm | 1/1 | - | 5 | 1 | 2 | 6 |
| d12-invalid-payload | answered | yes | sufficient | llm | 2/2 | - | 5 | 0 | 2 | 6 |
| d13-access-denied | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 6 |
| d14-downstream | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 6 |
| d15-two-faults | answered | yes | sufficient | llm | 2/2 | - | 6 | 0 | 2 | 6 |
| d16-nothing-failing | answered | yes | sufficient | llm | - | - | 6 | 0 | 2 | 5 |
| d17-exception | answered | yes | sufficient | llm | 1/1 | - | 5 | 0 | 2 | 5 |
| d18-hidden-cause | answered | NO | sufficient | llm | - | - | 5 | 0 | 2 | 6 |

## Cases that did not meet their expectations

- `d18-hidden-cause`: ended as `answered`.
  Summary given: The evidence confirms that order-worker invocations are timing out and the queue is backing up, but it contains no per-dependency timing data, so the slow dependency cannot be named. Recommend collecting per-call timing for the worker's downstream calls before attributing the slowness.
