# dev-v0: starter retrieval set

Sixteen queries with graded relevance judgments over the project corpus. It exists so that milestone M2 has something to measure against.

**Status: draft, not independently reviewed.** The queries and judgments were written together with the corpus, by the same author. That makes this a development set only. Scores measured on it are optimistic and must not be reported as holdout results. The holdout set is written separately in M7.

## Files

- `queries.jsonl`: one query per line, with `_id`, `text` and `answerable`.
- `qrels.tsv`: `query-id`, `section-id`, `score`.

## Judgments

Judgments point at sections (`<doc_id>#<section-slug>`), not at chunks, so they survive a change of chunker. A chunk inherits the score of its section.

| Score | Meaning |
|---|---|
| 3 | Directly answers the query |
| 2 | Relevant |
| 1 | Marginally related |

A section that is not listed for a query is unjudged, which is not the same as judged irrelevant. An unanswerable query has no judgments.
