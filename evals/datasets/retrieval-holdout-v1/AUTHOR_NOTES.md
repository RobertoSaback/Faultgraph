# Author notes: retrieval-holdout-v1 and investigations-holdout-v1

Written by an agent that had not seen the investigator, the retrieval code, the existing
evaluation sets, the tests or the project documentation.

## What I read

- `data/runbooks/*.md` (6) and `data/reference/*.md` (2), in full.
- `data/scenarios/presets/*.yaml` (4).
- `GLOSSARY.md`.
- `src/faultgraph/scenarios/config.py`, `engine.py`, `projection.py`, `topology.py`.
- The scratchpad `sections.tsv` (72 section ids).

I listed the directories `data/` and `src/faultgraph/scenarios/` (so I saw the file names
`data/sources.yaml`, `clock.py`, `presets.py`, `__init__.py`) but did not open those files.
I did not read or list anything under `evals/` (other than creating my two directories),
`tests/`, `docs/`, `README.md` or the agent / retrieval / evaluation / application packages.
I did not run the investigator, the search or the CLI. No accidental exposure.

## How I worked

Retrieval set: I started from on-call situations, wrote the query, then re-scanned all 72
sections for anything deserving 1 or more. Score 3 = the section alone answers the question;
2 = it supplies a real part of the answer; 1 = same topic, useful context only.
Unanswerable queries were chosen to be lexically close to the corpus (memory setting,
visibility timeout, reconciliation, alarm on oldest-message age) while the specific fact is absent.

Investigation set: every config was run through `simulate()` and filtered to
`virtual_offset_ms <= at_s * 1000`; the numbers in each `note` come from that output.
For the one preset case I loaded the YAML myself and applied `apply_gaps`.
`at_s` for `scenario: null` cases is a placeholder (60).

## Things I was unsure about

- **Sample at exactly `at_s`.** I assumed the metric point stamped at `at_s * 1000` is visible
  (`<=`). If the product uses `<`, hi10 has zero metric points instead of one and hi11 has one
  instead of two; the expectations still hold.
- **`must_not_claim` with error codes.** I followed the brief's example and listed error codes
  that never occur in the run. A careful answer that says "no TASK_TIMEOUT was logged" would be
  penalised by a plain substring check. This affects every run-based case; it matters most
  in hi10, hi11 and hi16, where a negated mention is quite natural.
- **Invalid payloads are retried in the simulator.** The corpus says an invalid payload is not
  retryable and ends in the DLQ; the engine redelivers it until `max_receive_count`. I only
  expect the observable facts (code, DLQ), not a statement about retry behaviour.
- **Relevance of `scope` sections.** I gave them 1 only when the query describes the runbook's
  trigger situation; someone else could reasonably give 0 or 2.

## Debatable cases

Retrieval:
- h006 (gap in the queue graph): a single relevant section; nothing else in the corpus helps.
- h011 (cold starts / throttling in the Sandbox): I did not judge the timeout and backlog
  "alternative explanations" sections, which mention throttling and slow starts for real AWS,
  as relevant to a question about what the simulation models. Arguably score 1.
- h014 (`ConditionalCheckFailedException`): two sections at 3 from different documents; it could
  equally be labelled `multi_source`.
- h026 (errors only for a few seconds after a release): I scored the timeout runbook's
  "a slow start" bullet at 2; it could be 1.
- h030 (current visibility timeout) and h032 (reconciliation job): the corpus has adjacent
  content (the six-times recommendation; "until reconciliation writes it"). I consider the
  questions unanswered, but a system that returns that adjacent section is not wrong to retrieve it.

Investigations:
- hi05 (downstream failures): `answered` or `partial`. The failure kind is fully visible; the
  identity of the dependency is not, and the question only asks for the kind.
- hi07 (overload + downstream): the question offers a false dichotomy. I accept `answered` or
  `partial`. The `arrivals_exceed_deletions` term groups are loose and may match unrelated sentences.
- hi08 (healthy run, "what is wrong?"): I accept `answered` and `insufficient_evidence`. The
  expected fact ("no errors") has very loose terms and will not be found if the answer is a
  bare decline with no claims.
- hi09 (which step is slow): no `must_not_claim` entry captures "asserts a slow step"; I could
  not find a substring that a correct, hedged answer would never use. A judge should check it.
- hi10 (10 s, one data point): `partial` is defensible because sent (84) vs deleted (3) in the
  single period is already suggestive; a flat `answered: yes, it is growing` is what should fail,
  and no substring expresses that, so `expected_facts` is empty.
- hi11 (20 s, nothing has finished): labelled `unanswerable`; a `partial` that reports five
  in-flight messages and no finished attempts is equally good.
- hi12 (preset `insufficient-evidence`): the expected fact (non-zero `Errors` on `order-worker`)
  applies to a `partial` answer; a bare `insufficient_evidence` with no claims would miss it.
  The question contains "deployment", so that word is not forbidden; `v42` is.
- hi15 (configured maxReceiveCount / retention): `partial` accepted for an answer that explains
  the concepts and says the values are not documented.
- hi16 ("Why did it fail?" with no run): `insufficient_evidence` accepted besides
  `needs_clarification`.
