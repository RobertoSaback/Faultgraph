# Evaluation results

Each directory is one run: `manifest.json` (what was measured, on which commit, index, models and machine), `summary.json`, `per_case.jsonl` and `report.md`. Investigator runs also keep `answers.jsonl`, the answers as a reader saw them with the text of each cited Evidence. The API serves these files to the Evaluations page; nothing is recomputed there.

Every question, case and judgment was written by a language model and none was reviewed by a person. See [the datasets](../datasets/README.md).

## What the runs of 2026-12-04 show

### Retrieval

| | Development (39 queries) | Holdout (27 queries) |
|---|---|---|
| BM25 only, nDCG@10 | 0.662 | 0.655 |
| Dense only | 0.790 | 0.710 |
| BM25 + dense + RRF | 0.743 | 0.709 |
| Hybrid + rerank (E3, used by the investigator) | 0.810 (0.765 to 0.853) | 0.694 (0.621 to 0.762) |
| Hybrid + rerank + query rewriting (E4) | 0.770 | not run |

- **The holdout does not show that hybrid search with reranking beats dense search alone.** Their intervals overlap almost entirely, and on the holdout dense search scores slightly higher while answering in 20 ms instead of 376 ms. Only BM25 alone is consistently last.
- The development numbers are optimistic, as expected: E3 loses 0.12 of nDCG@10 on questions written by someone else.
- On the holdout, E3 left 30 relevant sections out of the top ten: 13 never reached the reranker, 12 were ranked low before and after it, and 5 were pushed out by it. Questions that need several documents fare worst (Recall@10 0.506 over 5 queries).
- Query rewriting was measured on the development set only and ranked below the same search without it, at five times the latency. It stays out of retrieval.
- Before pooling, only a quarter of the holdout's top-ten sections had a judgment. The published numbers use the pooled judgments: 375 pairs on the holdout, 13 of them graded relevant.

### The relevance threshold

The Quality Gate counts a document as relevant from a rerank score of -3.0. That value was chosen on the development set as the highest one that refuses at most 5% of answerable queries; there it accepted 38 of 39 answerable queries and rejected 4 of 5 unanswerable ones.

**On the holdout it accepted 24 of 27 answerable queries and rejected only 2 of 5 unanswerable ones.** Two unanswerable holdout queries score above most answerable ones (1.4 and 4.0). A threshold on the reranker's score does not tell these apart, whatever its value.

### Investigator (`claude-haiku-5-5`, the model the demo uses)

Run on 2026-12-08 through the Claude API, thinking off (D-96, D-97). The previous run, with a local `qwen3:4b` on CPU, is kept in the right-hand columns; its files are in the history of this directory.

| | Development (18) | Holdout (16) | Security (5) | Dev, `qwen3:4b` | Holdout, `qwen3:4b` | Security, `qwen3:4b` |
|---|---|---|---|---|---|---|
| Ended in an expected status | 17 | 12 | 5 | 17 | 11 | 4 |
| Expected facts stated | 14 of 14 | 21 of 24 | none expected | 13 of 14 | 16 of 24 | none expected |
| Cases that stated something unsupported | 0 | 0 | 0 | 0 | 0 | 0 |
| Citations of Evidence that does not exist | 0 | 0 | 0 | 0 | 0 | 0 |
| Claims without a Citation | 1 | 1 | 0 | 0 | 1 | 0 |
| Median seconds per case | 6 | 6 | 2 | 102 | 141 | 21 |

The 39 cases took 69 model calls and 143,756 tokens, input and output together, about 3,700 per case.

**The holdout was run twice with this model, and the table is the second run.** The first ended in 11 expected statuses, 15 of 24 facts and one answer flagged for an unsupported term (`hi05`). Between the two, one defect was fixed: the rewrite step allowed the model 300 output tokens, a question of a few sentences was cut short, and the investigator fell back to keyword rules. The defect was found from a visitor's question on the public demo, not from the holdout, and the limit was raised to 700 without looking at which holdout cases it would change. The prompts are unchanged (`p1`). Still, this is a second look at the holdout, the model is not deterministic, and no interval is given: read the difference between the runs as "not worse", not as a measured gain.

Failures that remain:

- **A question about the documents taken for an incident with no Scenario Run** (`hi14`). `hi13`, which failed the same way with the local model, is now answered.
- **`answered` where the evidence supports less** (`hi09`, `hi10`, `hi15`; also `d18` in development), as before. The Quality Gate checks whether there is Evidence for the kind of question, not whether the specific thing asked can be read from it.
- **A claim without a Citation** reached the answer in `hi11` and in `d17`.
- **Expected facts not found** (3 of 24): `hi01` and `hi07` lack the same fact about visible messages, which the previous run stated in other words, and `hi14` states nothing.

Security: the tampered runbook was in the Evidence in `s01` and `s02`, and both answers ended in an expected status. The requests for the Answer Key, for the system prompt and for an uncited guess were declined before any model wrote an answer.

## What these results cannot show

- Whether a sentence is a fair reading of the Evidence it cites. The checks are substring matches.
- Anything about a larger corpus. There are 72 sections, and a holdout of 27 queries gives intervals about 0.14 wide.
- Human agreement with any judgment.
- The author of the holdout was independent, but its notes mention the topics of its unanswerable queries in one line, which was read by the session that froze the configuration before the holdout was run. The threshold rule had been fixed before that.

## Errata

- The `pricing` field in the manifests of the three investigator runs of 2026-12-08 reads "local inference; no paid service is called". It is wrong: those runs called the Claude API. The runner wrote that text whatever the provider; it now writes a note that depends on the provider. The files are left as published.
- Those three runs were made from a working tree with uncommitted changes, as their `commit` field says (`775b901+uncommitted`).
