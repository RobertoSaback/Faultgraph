# Retrieval evaluation: retrieval-dev-v1

- Dataset fingerprint: `sha256:4a2f520f32510f82`, plus 661 pooled judgments
- Index version: `idx_13041c358dee`
- Commit: `a3fac7f`, code version 0.1.0
- Run at: 2026-12-04T09:57:05+00:00
- Machine: x86_64, Linux, CPU only
- Embedding model: `BAAI/bge-small-en-v1.5@5c38ec7c405e`
- Rerank model: `cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c44`
- Rewrite model (E4 only): `qwen3:4b`
- Queries: 39 answerable, 5 unanswerable (excluded from the ranking metrics)
- Binary relevance: grade 2 or higher

Metrics are computed over sections. Latency is warm, per query, summed over stages.
E4 searches the rewritten variants and the original query and fuses the lists; its latency excludes the model call that writes the variants. `Judged@10` is the share of the top 10 that has a Relevance Judgment; the rest counts as irrelevant.

| Config | Setup | P@5 | R@5 | R@10 | MRR@10 | nDCG@10 | Judged@10 | p50 ms | p95 ms |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| E0 | BM25 only | 0.303 | 0.532 | 0.689 | 0.743 | 0.662 | 1.00 | 0.2 | 0.2 |
| E1 | Dense only | 0.390 | 0.666 | 0.851 | 0.896 | 0.790 | 1.00 | 14.9 | 22.0 |
| E1r | Dense + rerank | 0.369 | 0.647 | 0.821 | 0.906 | 0.803 | 1.00 | 348.5 | 448.6 |
| E2 | BM25 + dense + RRF | 0.385 | 0.640 | 0.812 | 0.785 | 0.743 | 1.00 | 15.3 | 18.3 |
| E3 | E2 + rerank | 0.385 | 0.675 | 0.817 | 0.932 | 0.810 | 1.00 | 367.5 | 424.4 |
| E4 | E3 + query rewriting | 0.380 | 0.662 | 0.789 | 0.886 | 0.770 | 1.00 | 1803.9 | 2082.7 |

## How sure these numbers are

95% bootstrap intervals for the mean over 39 queries. Two configurations whose intervals overlap are not shown to differ by this dataset.

| Config | Recall@10 | nDCG@10 |
|---|---|---|
| E0 | 0.689 (0.589 to 0.788) | 0.662 (0.584 to 0.740) |
| E1 | 0.851 (0.772 to 0.919) | 0.790 (0.729 to 0.844) |
| E1r | 0.821 (0.743 to 0.892) | 0.803 (0.750 to 0.850) |
| E2 | 0.812 (0.728 to 0.888) | 0.743 (0.671 to 0.807) |
| E3 | 0.817 (0.749 to 0.884) | 0.810 (0.765 to 0.853) |
| E4 | 0.789 (0.710 to 0.863) | 0.770 (0.708 to 0.828) |

## E3 by kind of query

| Kind | Queries | R@10 | MRR@10 | nDCG@10 |
|---|---:|---:|---:|---:|
| conditional | 7 | 0.800 | 1.000 | 0.820 |
| identifier | 5 | 0.935 | 0.900 | 0.836 |
| multi_source | 5 | 0.681 | 0.767 | 0.680 |
| paraphrase | 22 | 0.827 | 0.955 | 0.831 |

## Relevant sections that E3 left out of the top 10

| Where it was lost | Sections |
|---|---:|
| retrieved, but fused below the rerank cut | 10 |
| in the top 10 after fusion, pushed out by the reranker | 12 |
| reranked, and placed below the top 10 both before and after | 11 |

- `q001`: `runbook-dlq-recovery#read-only-diagnostic-queries` (demoted_by_reranker)
- `q004`: `runbook-idempotency#architecture-assumptions` (ranked_low), `runbook-idempotency#how-the-worker-stays-idempotent` (cut_before_rerank), `runbook-idempotency#partial-batch-responses` (ranked_low)
- `q005`: `runbook-sqs-backlog#alternative-explanations` (demoted_by_reranker), `runbook-sqs-backlog#read-only-diagnostic-queries` (demoted_by_reranker), `runbook-sqs-backlog#scope` (demoted_by_reranker)
- `q008`: `runbook-deployment-regression#architecture-assumptions` (demoted_by_reranker)
- `q011`: `runbook-dlq-recovery#retryable-and-non-retryable-failures` (cut_before_rerank)
- `q016`: `runbook-idempotency#evidence-required` (ranked_low), `runbook-idempotency#verification` (ranked_low)
- `q017`: `runbook-sqs-backlog#evidence-required` (cut_before_rerank), `runbook-sqs-backlog#read-only-diagnostic-queries` (cut_before_rerank), `runbook-sqs-backlog#the-three-causes-of-a-backlog` (cut_before_rerank)
- `q019`: `runbook-order-worker-timeout#what-a-timeout-does-not-tell-you` (demoted_by_reranker)
- `q020`: `runbook-order-worker-timeout#evidence-required` (demoted_by_reranker)
- `q021`: `runbook-deployment-regression#architecture-assumptions` (ranked_low)
- `q022`: `runbook-deployment-regression#correlation-is-not-causation` (ranked_low)
- `q025`: `runbook-idempotency#evidence-required` (ranked_low), `runbook-idempotency#how-the-worker-stays-idempotent` (demoted_by_reranker), `sandbox-architecture#order-states` (cut_before_rerank)
- `q026`: `runbook-idempotency#architecture-assumptions` (ranked_low), `runbook-idempotency#how-the-worker-stays-idempotent` (cut_before_rerank), `runbook-idempotency#human-remediation` (cut_before_rerank), `sandbox-architecture#delivery-guarantees` (ranked_low)
- `q029`: `sandbox-architecture#order-flow` (demoted_by_reranker)
- `q035`: `runbook-order-worker-timeout#read-only-diagnostic-queries` (demoted_by_reranker)
- `q036`: `runbook-sqs-backlog#evidence-required` (ranked_low), `runbook-sqs-backlog#the-three-causes-of-a-backlog` (demoted_by_reranker)
- `q042`: `sandbox-architecture#order-flow` (cut_before_rerank)
- `q043`: `runbook-iam-access-denied#symptoms` (cut_before_rerank), `runbook-order-worker-timeout#read-only-diagnostic-queries` (ranked_low)
- `q044`: `sandbox-architecture#components` (demoted_by_reranker)

## Queries where E3 did not put a relevant section first

- `q010`: MRR 0.33, top: `runbook-order-worker-timeout#architecture-assumptions`
- `q019`: MRR 0.50, top: `runbook-sqs-backlog#alternative-explanations`
- `q027`: MRR 0.50, top: `runbook-iam-access-denied#alternative-explanations`
- `q035`: MRR 0.50, top: `runbook-order-worker-timeout#human-remediation`
- `q043`: MRR 0.50, top: `runbook-sqs-backlog#alternative-explanations`

## Telling answerable from unanswerable

The Quality Gate treats a document as relevant from a rerank score of -3.0. With that threshold, the best-scoring document was accepted for 38 of 39 answerable queries and rejected for 4 of 5 unanswerable ones.

Unanswerable, best score: `q039` -6.346, `q041` -4.202, `q015` -3.722, `q040` -3.374, `q038` -0.364

Answerable, five lowest best scores: `q022` -7.149, `q028` -2.931, `q020` -2.836, `q017` -1.031, `q036` -0.733
