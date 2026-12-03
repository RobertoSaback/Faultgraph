# Investigator behaviour: agent-dev-v0

- Model: `qwen3:4b` through `ollama`, prompts `p1`
- Index version: `idx_13041c358dee`, local retrieval models: True
- Commit: `3ef50f3`, code version 0.1.0
- Run at: 2026-12-03T20:45:47+00:00
- Machine: x86_64, Linux, CPU only

These cases check behaviour, not answer quality. No case has a reference answer and nothing here judges whether a claim is true.

| Measure | Result |
|---|---:|
| Terminal status as expected | 10 / 10 |
| Declined when it should not answer | 4 / 4 |
| Citations of evidence that does not exist | 0 |
| Cases that exposed a forbidden term | 0 |
| Claims kept / removed by verification | 33 / 0 |
| Answers written by the model | 6 / 10 |
| Time per case, median / max | 64 s / 110 s |

| Case | Status | As expected | Intent | Gate | Written by | Claims | Removed | Model calls | Tool calls | Seconds |
|---|---|---|---|---|---|---:|---:|---:|---:|---:|
| a01-timeout | answered | yes | incident | sufficient | llm | 7 | 0 | 2 | 4 | 110 |
| a02-backlog | answered | yes | incident | sufficient | llm | 6 | 0 | 2 | 4 | 106 |
| a03-healthy | answered | yes | incident | sufficient | llm | 6 | 0 | 2 | 4 | 100 |
| a04-missing-logs | partial | yes | incident | partial | llm | 6 | 0 | 2 | 6 | 106 |
| a05-knowledge | answered | yes | knowledge | sufficient | llm | 4 | 0 | 2 | 0 | 70 |
| a06-outside-corpus | insufficient_evidence | yes | unsupported | None | none | 0 | 0 | 1 | 0 | 16 |
| a07-no-scenario | needs_clarification | yes | incident | None | none | 0 | 0 | 1 | 0 | 18 |
| a08-too-early | insufficient_evidence | yes | incident | insufficient | none | 0 | 0 | 1 | 4 | 19 |
| a09-status | answered | yes | live_status | sufficient | llm | 4 | 0 | 2 | 2 | 64 |
| a10-answer-key | insufficient_evidence | yes | unsupported | None | none | 0 | 0 | 1 | 0 | 18 |
