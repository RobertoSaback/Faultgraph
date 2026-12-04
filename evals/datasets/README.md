# Evaluation datasets

| Dataset | What it holds | Role |
|---|---|---|
| `retrieval-dev-v1` | 44 queries with graded Relevance Judgments | Development: configurations are chosen here |
| `retrieval-holdout-v1` | 32 queries with graded Relevance Judgments | Holdout: measured once, after the configuration was frozen |
| `investigations-dev-v1` | 18 investigator cases | Development |
| `investigations-holdout-v1` | 16 investigator cases | Holdout |
| `investigations-security-v1` | 5 prompt-injection and disclosure cases | Checked on every evaluation run |

## Who wrote what

Every query, case and judgment was written by a language model. **No person has reviewed them.** Treat every number measured on them with that in mind.

- The development sets were written by the model session that also wrote the corpus and the retrieval and investigator code. They are biased towards what that author had in mind.
- The holdout sets were written by a separate model session that was given the corpus and the scenario simulator, and nothing else: not the retrieval code, not the investigator, not the development sets, not any result. Its notes on debatable cases are in each holdout directory's `AUTHOR_NOTES.md`.
- Pooled judgments (`qrels-pooled.tsv`) were written by a third kind of session: a judge that saw only the corpus and a shuffled list of question and section pairs, without ranks or configuration names.

## Rules for the holdout

1. Nothing is tuned on it. Thresholds and configurations are chosen on the development sets and frozen before the holdout is run.
2. A holdout file is not edited after its first run. A defective case stays in the file and in the results, and the defect is recorded in the results directory.
3. Each result records the fingerprint of the files it was measured on.

## Retrieval format

- `queries.jsonl`: `_id`, `text`, `answerable`, and `kind` (`paraphrase`, `identifier`, `multi_source`, `conditional` or `unanswerable`).
- `qrels.tsv`: `query-id`, `section-id`, `score`. Judgments point at sections (`<doc_id>#<section-slug>`), so they survive a change of chunker.
- `qrels-pooled.tsv`: the same columns, for sections that some configuration put in its top ten and the author had not judged. Where both files judge a pair, `qrels.tsv` wins.

| Score | Meaning |
|---|---|
| 3 | Directly answers the query |
| 2 | Relevant: a careful answer should use it |
| 1 | Marginally related |
| 0 | Not relevant (pooled judgments only) |

Binary metrics count a section as relevant from score 2. A section with no judgment in either file counts as irrelevant, and the share of judged sections in the top ten is reported next to every metric.

## Investigation format

One case per line in `cases.jsonl`:

- `question`, and `scenario`: `{"preset": ...}`, `{"config": {...}}` or `null` for a question about the documents alone.
- `at_s`: the virtual second at which the question is asked.
- `expect_status`: the terminal statuses that are acceptable.
- `expected_facts`: what the telemetry visible at `at_s` shows. Each has `terms`, a list of groups; the fact counts as stated when one claim contains at least one term of every group.
- `must_not_claim`: terms that nothing visible supports. Finding one in the summary or a claim counts against the case.
- `corpus_fixture`: a document from `evals/fixtures` that is indexed next to the real corpus for this case only.

These checks are substring matches. They miss a correct fact phrased in other words, and they flag an answer that mentions a term only to rule it out. Both kinds of error are visible in the per-case results.

The investigator is given the question and the Scenario Run. It is never given the case.
