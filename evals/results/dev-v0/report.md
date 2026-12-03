# Retrieval evaluation: dev-v0

- Index version: `idx_13041c358dee`
- Commit: `d00c41b`, code version 0.1.0
- Run at: 2026-12-03T19:32:48+00:00
- Machine: x86_64, Linux, CPU only
- Embedding model: `BAAI/bge-small-en-v1.5@5c38ec7c405e`
- Rerank model: `cross-encoder/ms-marco-MiniLM-L6-v2@233902d25c44`
- Queries: 15 answerable, 1 unanswerable (excluded from these metrics)
- Binary relevance: grade 2 or higher

Metrics are computed over sections. Latency is warm, per query, summed over stages.

| Config | Setup | P@5 | R@5 | R@10 | MRR@10 | nDCG@10 | p50 ms | p95 ms | Degraded |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| E0 | BM25 only | 0.293 | 0.616 | 0.707 | 0.722 | 0.645 | 0.2 | 0.4 | 0 |
| E1 | Dense only | 0.320 | 0.704 | 0.920 | 0.889 | 0.804 | 14.8 | 16.7 | 0 |
| E1r | Dense + rerank | 0.347 | 0.740 | 0.903 | 0.922 | 0.839 | 318.8 | 372.2 | 0 |
| E2 | BM25 + dense + RRF | 0.347 | 0.751 | 0.890 | 0.730 | 0.716 | 14.6 | 16.5 | 0 |
| E3 | E2 + rerank | 0.347 | 0.740 | 0.890 | 0.922 | 0.826 | 335.4 | 413.4 | 0 |

## Queries where a configuration missed at rank 1

- `E0` `q001`: MRR 0.50, top: `runbook-dlq-recovery#retention`
- `E0` `q003`: MRR 0.33, top: `runbook-order-worker-timeout#alternative-explanations`
- `E0` `q007`: MRR 0.50, top: `runbook-iam-access-denied#architecture-assumptions`
- `E0` `q010`: MRR 0.50, top: `runbook-order-worker-timeout#architecture-assumptions`
- `E0` `q014`: MRR 0.00, top: `order-event-contract#event-envelope`
- `E0` `q016`: MRR 0.00, top: `runbook-idempotency#human-remediation`
- `E1` `q010`: MRR 0.33, top: `runbook-order-worker-timeout#architecture-assumptions`
- `E1` `q011`: MRR 0.50, top: `runbook-dlq-recovery#scope`
- `E1` `q012`: MRR 0.50, top: `runbook-idempotency#how-the-worker-stays-idempotent`
- `E1r` `q004`: MRR 0.50, top: `runbook-idempotency#human-remediation`
- `E1r` `q010`: MRR 0.33, top: `runbook-order-worker-timeout#architecture-assumptions`
- `E2` `q001`: MRR 0.50, top: `runbook-dlq-recovery#retention`
- `E2` `q003`: MRR 0.50, top: `runbook-order-worker-timeout#alternative-explanations`
- `E2` `q007`: MRR 0.50, top: `runbook-iam-access-denied#architecture-assumptions`
- `E2` `q010`: MRR 0.50, top: `runbook-order-worker-timeout#architecture-assumptions`
- `E2` `q011`: MRR 0.50, top: `runbook-dlq-recovery#scope`
- `E2` `q014`: MRR 0.25, top: `order-event-contract#event-envelope`
- `E2` `q016`: MRR 0.20, top: `sandbox-architecture#order-states`
- `E3` `q004`: MRR 0.50, top: `runbook-idempotency#human-remediation`
- `E3` `q010`: MRR 0.33, top: `runbook-order-worker-timeout#architecture-assumptions`
