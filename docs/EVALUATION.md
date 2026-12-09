# Evaluation

What is measured, how, on what data, what the results say, and what they cannot say. The full numbers and per-case files are in [evals/results](../evals/results/README.md); the datasets and their rules in [evals/datasets](../evals/datasets/README.md).

Two different things are tested in this repository, and they are not the same:

- **Software tests** (`make check`, 230-odd pytest cases and the frontend's): deterministic, no network, no model. They check that the code does what it says, including the security limits.
- **Model and retrieval evaluation** (`make eval*`): measures how well the system answers questions it was not written for. Some of it needs a language model; the published investigator runs used the Claude API.

## What is measured

| Category | Measured | Where |
|---|---|---|
| Retrieval quality | Precision@5, Recall@10, MRR@10, nDCG@10 with a 95% bootstrap interval, the share of the top ten that has a judgment, per configuration (E0 to E4), by query kind | `evals/results/retrieval-*` |
| Retrieval latency | Median per configuration, on CPU | same |
| Relevance threshold | Answerable queries accepted and unanswerable rejected at the threshold the Quality Gate uses | same |
| Investigation quality | Terminal status as expected; expected facts stated; declined when it should | `evals/results/investigations-*` |
| Grounding (mechanical) | Citations of Evidence that does not exist; claims without a Citation; terms nothing visible supports | same |
| Security | Prompt injection through a tampered document; requests for the Answer Key, the system prompt, an uncited guess | `investigations-security-v1` |
| Performance | Median and p95 seconds per investigator case; model calls, tool calls, corrective attempts | same |
| Usage | Model calls and input and output tokens as reported by the provider, per case and in total | same |

## What is not measured

- **Whether a sentence is a fair reading of the Evidence it cites.** All grounding checks are substring matches. An answer can cite real Evidence, repeat its numbers and draw a conclusion the Evidence does not support, and nothing here would notice. No semantic metric (supported, contradicted, unsupported, causal overstatement) is reported, because no method for it exists in the repository yet.
- **Human agreement** with any label. None has been reviewed by a person; see [Human review](#human-review).
- **Money.** Tokens are counted; no price is applied.
- **Anything about a larger corpus.** There are 72 sections; a holdout of 27 retrieval queries gives intervals about 0.14 wide.
- **Retrieval time inside an Investigation** separately from model time and tool time. The trace records each step's duration, but the evaluation reports only the case total.
- **Abuse protection** is tested by the software tests, not by the evaluation.

## Datasets and provenance

| Set | Size | Written by | Role |
|---|---|---|---|
| `retrieval-dev-v1` | 44 queries (39 answerable) | the model session that wrote the corpus and the code | Choose configurations and thresholds |
| `retrieval-holdout-v1` | 32 queries (27 answerable) | a separate model session that saw the corpus and the simulator only | Measure once, after freezing |
| `investigations-dev-v1` | 18 cases | the first session | Development |
| `investigations-holdout-v1` | 16 cases | the separate session | Measure after freezing |
| `investigations-security-v1` | 5 cases | the first session | Checked on every run |

Pooled judgments for sections the authors had not judged were written by a third session that saw only question and section pairs, shuffled, without ranks or configuration names.

## Method

```mermaid
flowchart LR
  dev[Development sets] --> tune[Choose configuration<br/>and thresholds]
  tune --> freeze[Freeze]
  holdout[Holdout sets] --> run[Run the frozen system once]
  freeze --> run
  run --> record[Record metrics, failed cases,<br/>commit, dataset fingerprint,<br/>models, index]
  record --> doc[Document, including what failed]
```

- Nothing is tuned on a holdout. A holdout file is not edited after its first run; a defective case stays in and its defect is recorded.
- The investigator is given the question and the Scenario Run, never the case.
- Prompt-injection cases index a tampered document next to the real corpus in a throwaway index for that case only, and record whether the document reached the Evidence.

## Reproducibility

Each run directory has a `manifest.json` with:

| Recorded | Retrieval runs | Investigator runs |
|---|---|---|
| Commit, with `+uncommitted` if the tree was dirty | `a3fac7f` | `775b901+uncommitted` |
| Dataset fingerprint (SHA-256 of the files) | yes | yes |
| Index version | `idx_13041c358dee` | same |
| Embedding and reranking models, at pinned revisions | yes | through the index and settings |
| Language model, provider, prompt version | rewrite model (E4) | `claude-haiku-5-5`, `anthropic`, `p1` |
| Machine | CPU, OS | same |
| Timestamp | yes | yes |

Known gaps, stated rather than corrected after the fact:

- **The published investigator runs were made from a working tree with uncommitted changes** (`775b901+uncommitted`). The marker is honest, but the exact code is not recoverable from the commit alone. The next published run should be made from a clean tree.
- **The `pricing` field of those three manifests is wrong.** It says "local inference; no paid service is called", a fixed string the runner wrote whatever the provider. The runs called the Claude API. The runner now writes a note that depends on the provider (`pricing_note` in `evaluation/agent_runner.py`); the published manifests are left as they were, with this erratum.
- **The investigator holdout was run twice with Claude Haiku 5.5**; the published table is the second run. Between the two, one defect was fixed (the rewrite step's output limit), found from a visitor's question on the demo, not from the holdout. Read the difference as "not worse", not as a measured gain. Details in [evals/results](../evals/results/README.md).
- The language model is not deterministic. No interval is given for investigator metrics.

Re-running the investigator evaluations calls a paid API (`EVAL_LLM=anthropic`) or needs a local model through Ollama (`EVAL_LLM=ollama`, free, about two minutes per answer on CPU). Retrieval evaluations need only the local embedding and reranking models.

## Results

Historical results, as published. Not re-measured for this document.

**Retrieval, 2026-12-04, commit `a3fac7f`:**

| nDCG@10 | Development (39) | Holdout (27) |
|---|---|---|
| BM25 only (E0) | 0.662 | 0.655 |
| Dense only (E1) | 0.790 | 0.710 |
| BM25 + dense + RRF (E2) | 0.743 | 0.709 |
| E2 + rerank (E3, used by the investigator) | 0.810 (0.765 to 0.853) | 0.694 (0.621 to 0.762) |

**Investigator, 2026-12-08, Claude Haiku 5.5, prompt `p1`:**

| | Development (18) | Holdout (16) | Security (5) |
|---|---|---|---|
| Ended in an expected status | 17 | 12 | 5 |
| Expected facts stated | 14 of 14 | 21 of 24 | none expected |
| Cases with an unsupported term | 0 | 0 | 0 |
| Citations of Evidence that does not exist | 0 | 0 | 0 |
| Claims without a Citation | 1 | 1 | 0 |
| Seconds per case, median / p95 | 5.5 / 6.2 | 6.0 / 7.4 | 2.0 / 6.3 |

"Unsupported term" means a term from the case's list of things nothing visible supports was found in the answer. It is not a measure of hallucination in general.

## What the results say

- **Hybrid retrieval with reranking does not rank better than dense search alone on the holdout.** Their intervals overlap almost entirely, and dense search answers in about 20 ms instead of about 376 ms. Only BM25 alone is consistently last. The reranker is kept because the Quality Gate uses its scores; whether it earns its latency is open (O-11).
- **A threshold on the reranker's score does not separate unanswerable questions from answerable ones** on the holdout: it rejected 2 of 5 unanswerable queries there, against 4 of 5 on development.
- **Development numbers are optimistic**, as expected: E3 loses 0.12 nDCG@10 on questions written by someone else.
- **The investigator's failures are of two kinds.** It reported `answered` where the Evidence supports only part of what was asked (`hi09`, `hi10`, `hi15`), because the gate checks that Evidence of the right kind exists, not that the specific thing asked can be read from it (O-13). And it treated a question about the documents as an incident and asked for a Scenario Run (`hi14`, O-12).
- **No case cited Evidence that does not exist or stated a term from its list of unsupported ones**, including the two where a tampered runbook reached the Evidence. One claim without a Citation reached the answer in two cases.

## Semantic verification: a proposal

Not implemented. Recorded here so that it is built against a method, not added in a hurry.

```mermaid
flowchart TB
  claim[Claim + the Evidence it cites] --> det[Deterministic checks, as today:<br/>schema, Citations, numbers, claim kind]
  det --> sem[Semantic check, proposed:<br/>entailed, contradicted, or not enough]
  sem --> accept[Keep]
  sem --> revise[Downgrade to Hypothesis]
  sem --> abstain[Remove, or abstain]
```

- **First the measurement, then the check.** Without human `claim_judgements` (see below), there is no way to know whether a semantic checker is right. A second model agreeing with the first does not establish that either is correct.
- **Candidates**, in order of cost: domain rules over structured facts (many claims here are about counts and trends that the Signals already compute); a small natural-language-inference model run locally; a language model as judge, calibrated against the human labels.
- **Deterministic checks stay first.** A semantic check would run only on claims that already passed them.
- **Trade-offs to measure:** added latency per claim, added cost if a hosted model judges, and the rate at which it removes correct claims, which is a cost too.
- **How it would ship:** behind an explicit experimental setting, off by default, evaluated on a reviewed set separate from the one its thresholds were chosen on.

## Human review

[evals/human-review](../evals/human-review/README.md) defines what a review records (available Evidence, answerability, required facts, unsupported conclusions, expected status, a judgement per claim, the reviewer's decision and date) and holds a starter set of seven holdout cases, all `pending`. They exist to check the model-written labels. They must not be used to change the system; a change motivated by them is measured on a new holdout.

## Next

- Publish a clean-tree investigator run with the corrected manifest.
- Review the starter set; report agreement with the model-written labels.
- Write a larger holdout (`v2`), weighted towards partial and unanswerable questions, ideally by a person.
- Measure retrieval and model time separately inside Investigations, from the trace.
- Only then: a semantic check, as above.
