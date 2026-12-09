# Human review

Every dataset in `evals/datasets` was written by language models and **none has been reviewed by a person**. This directory is where that changes. Nothing in it has been reviewed yet: every record says `"reviewer_decision": "pending"`, and no number anywhere in the repository rests on it.

## What a review records

One JSON object per line. The first fields are copied from the source case; the review fields stay `null` until a person fills them.

| Field | Filled by | Meaning |
|---|---|---|
| `review_id`, `source_case`, `selected_because` | selection | Which case, and why it was picked |
| `question`, `scenario`, `at_s` | selection | What the investigator was asked, on what, and when |
| `model_written_expectation` | selection | The label a model wrote, kept for comparison |
| `observed_in_run` | selection | What the system did in a named, published run |
| `available_evidence` | reviewer | What the telemetry and documents visible at `at_s` actually show, with Evidence ids from the run's `answers.jsonl` |
| `expected_answerability` | reviewer | `answerable`, `partial` or `unanswerable`, from that Evidence alone |
| `required_facts` | reviewer | Facts a correct answer must state |
| `unsupported_conclusions` | reviewer | Conclusions the Evidence does not support, which an answer must not draw |
| `expected_terminal_state` | reviewer | The statuses that are correct |
| `claim_judgements` | reviewer | For each claim of the observed answer: `supported`, `contradicted`, `unsupported` or `causal_overstatement`, with a sentence of reason |
| `reviewer_decision` | reviewer | `agree` (the model's label stands), `amend` (the reviewer's fields replace it) or `discard` (the case is defective) |
| `reviewer`, `review_date`, `dataset_version` | reviewer | Who, when, and the version of this file |

`claim_judgements` is the measurement nothing else in the repository makes: whether a sentence is a fair reading of the Evidence it cites.

## The starter set

`candidates-v0.jsonl` holds seven cases from `investigations-holdout-v1` where the published run of 2026-12-08 failed a check or where the check itself is suspect: three `answered` where less was expected, one question about documents treated as an incident, one uncited claim, two expected facts the substring check did not find.

They come from the holdout, so the rules of the holdout apply. **These reviews check the labels; they must not be used to change the system.** A fix motivated by what a reviewer finds here is measured on a new holdout (`investigations-holdout-v2`), written the way v1 was, never on these cases.

## Next

1. Review the seven cases; record agreement with the model-written labels.
2. Grow the set with new cases, written by a person, weighted towards partial and unanswerable questions, where the holdout shows the investigator is weakest.
3. Report claim-level judgements (supported, contradicted, unsupported, causal overstatement) only once at least one person has reviewed a set, and say how many cases and reviewers it rests on.
