# Retrieval evaluation: retrieval-holdout-v1

- Dataset fingerprint: `sha256:7c8026268fec4c1c`, plus 375 pooled judgments
- Index version: `idx_13041c358dee`
- Commit: `a3fac7f`, code version 0.1.0
- Run at: 2026-12-04T09:57:54+00:00
- Machine: x86_64, Linux, CPU only
- Embedding model: `BAAI/bge-small-en-v1.5@5c38ec7c405e`
- Rerank model: `cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c44`
- Rewrite model (E4 only): `None`
- Queries: 27 answerable, 5 unanswerable (excluded from the ranking metrics)
- Binary relevance: grade 2 or higher

Metrics are computed over sections. Latency is warm, per query, summed over stages.
E4 searches the rewritten variants and the original query and fuses the lists; its latency excludes the model call that writes the variants. `Judged@10` is the share of the top 10 that has a Relevance Judgment; the rest counts as irrelevant.

| Config | Setup | P@5 | R@5 | R@10 | MRR@10 | nDCG@10 | Judged@10 | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| E0 | BM25 only | 0.267 | 0.612 | 0.701 | 0.787 | 0.655 | 1.00 | 0.2 | 0.2 |
| E1 | Dense only | 0.326 | 0.623 | 0.732 | 0.813 | 0.710 | 1.00 | 19.8 | 27.9 |
| E1r | Dense + rerank | 0.281 | 0.580 | 0.695 | 0.818 | 0.690 | 1.00 | 383.0 | 453.9 |
| E2 | BM25 + dense + RRF | 0.289 | 0.589 | 0.696 | 0.813 | 0.709 | 1.00 | 15.6 | 18.2 |
| E3 | E2 + rerank | 0.281 | 0.580 | 0.721 | 0.830 | 0.694 | 1.00 | 376.1 | 453.6 |

## How sure these numbers are

95% bootstrap intervals for the mean over 27 queries. Two configurations whose intervals overlap are not shown to differ by this dataset.

| Config | Recall@10 | nDCG@10 |
|---|---|---|
| E0 | 0.701 (0.572 to 0.831) | 0.655 (0.562 to 0.744) |
| E1 | 0.732 (0.601 to 0.850) | 0.710 (0.619 to 0.794) |
| E1r | 0.695 (0.572 to 0.807) | 0.690 (0.605 to 0.763) |
| E2 | 0.696 (0.577 to 0.811) | 0.709 (0.623 to 0.789) |
| E3 | 0.721 (0.602 to 0.828) | 0.694 (0.621 to 0.762) |

## E3 by kind of query

| Kind | Queries | R@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|
| conditional | 4 | 0.750 | 0.875 | 0.792 |
| identifier | 6 | 0.778 | 0.917 | 0.799 |
| multi_source | 5 | 0.506 | 0.900 | 0.645 |
| paraphrase | 12 | 0.773 | 0.743 | 0.629 |

## Relevant sections that E3 left out of the top 10

| Where it was lost | Sections |
|---|---:|
| retrieved, but fused below the rerank cut | 13 |
| in the top 10 after fusion, pushed out by the reranker | 5 |
| reranked, and placed below the top 10 both before and after | 12 |

- `h001`: `runbook-idempotency#architecture-assumptions` (ranked_low), `runbook-idempotency#how-the-worker-stays-idempotent` (ranked_low), `runbook-idempotency#redelivery-is-normal` (demoted_by_reranker), `runbook-idempotency#reports` (demoted_by_reranker), `runbook-idempotency#symptoms` (cut_before_rerank)
- `h002`: `order-event-contract#validation-failures` (ranked_low), `runbook-dlq-recovery#reading-the-failures` (ranked_low)
- `h003`: `runbook-sqs-backlog#evidence-required` (ranked_low)
- `h004`: `sandbox-architecture#consistency-between-the-table-and-the-bucket` (cut_before_rerank)
- `h008`: `runbook-order-worker-timeout#evidence-required` (demoted_by_reranker)
- `h013`: `runbook-order-worker-timeout#architecture-assumptions` (cut_before_rerank)
- `h014`: `runbook-idempotency#evidence-required` (ranked_low)
- `h018`: `sandbox-architecture#order-flow` (cut_before_rerank)
- `h019`: `order-event-contract#validation-failures` (ranked_low), `runbook-iam-access-denied#evidence-required` (ranked_low), `runbook-iam-access-denied#symptoms` (cut_before_rerank)
- `h020`: `runbook-sqs-backlog#human-remediation` (cut_before_rerank), `runbook-sqs-backlog#symptoms` (ranked_low), `runbook-sqs-backlog#the-three-causes-of-a-backlog` (ranked_low)
- `h021`: `runbook-idempotency#evidence-required` (cut_before_rerank), `runbook-idempotency#how-the-worker-stays-idempotent` (demoted_by_reranker), `runbook-idempotency#reports` (cut_before_rerank), `runbook-idempotency#verification` (ranked_low), `sandbox-architecture#order-states` (cut_before_rerank)
- `h022`: `runbook-idempotency#evidence-required` (ranked_low)
- `h023`: `runbook-dlq-recovery#verification` (cut_before_rerank), `runbook-iam-access-denied#verification` (demoted_by_reranker)
- `h025`: `runbook-sqs-backlog#the-three-causes-of-a-backlog` (cut_before_rerank)
- `h027`: `order-event-contract#error-codes` (cut_before_rerank), `runbook-dlq-recovery#retryable-and-non-retryable-failures` (cut_before_rerank)

## Queries where E3 did not put a relevant section first

- `h004`: MRR 0.00, top: `sandbox-architecture#components`
- `h005`: MRR 0.50, top: `runbook-deployment-regression#scope`
- `h006`: MRR 0.17, top: `runbook-sqs-backlog#evidence-required`
- `h009`: MRR 0.25, top: `runbook-dlq-recovery#human-remediation`
- `h013`: MRR 0.50, top: `runbook-idempotency#redelivery-is-normal`
- `h023`: MRR 0.50, top: `runbook-iam-access-denied#human-remediation`
- `h026`: MRR 0.50, top: `runbook-deployment-regression#evidence-required`

## Telling answerable from unanswerable

The Quality Gate treats a document as relevant from a rerank score of -3.0. With that threshold, the best-scoring document was accepted for 24 of 27 answerable queries and rejected for 2 of 5 unanswerable ones.

Unanswerable, best score: `h029` -6.963, `h032` -4.807, `h028` -1.174, `h031` 1.419, `h030` 3.971

Answerable, five lowest best scores: `h004` -5.455, `h006` -4.371, `h011` -3.429, `h012` -2.421, `h024` -2.215
