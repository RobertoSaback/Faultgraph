# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M2 (hybrid retrieval). BM25, dense search, Reciprocal Rank Fusion and cross-encoder reranking run over the project corpus and are measured. The simulator and the investigator are not built yet.

## Run it locally

Requires [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and optionally Docker.

```bash
make setup   # install dependencies, including local models (CPU-only PyTorch)
make dev     # build the index, then API on :8000 and frontend on :3000
make check   # lint, type checks and tests
```

With Docker instead:

```bash
make up      # http://127.0.0.1:3000
make down
```

Nothing here calls AWS or any paid service. The first run downloads two small open models from Hugging Face. The Docker image carries no models yet, so search inside it is lexical-only and says so.

## Corpus

The corpus holds only documents written for this project: six runbooks and two reference documents about the Cloud Sandbox. Official AWS documentation is listed in the allowlist but disabled until its terms are reviewed.

```bash
make index                                                   # build the bundle
curl localhost:8000/api/v1/knowledge/sources                 # what is indexed
curl "localhost:8000/api/v1/knowledge/chunks?source_id=runbook-sqs-backlog"
```

## Retrieval

```bash
curl -X POST localhost:8000/api/v1/retrieval/search \\
  -H 'content-type: application/json' \\
  -d '{"query": "Would increasing the worker timeout fix this?"}'
```

The response carries every stage: the BM25 and dense lists, each candidate's rank in each, its fused score, its position before and after reranking, and per-stage timings. Scores are raw model outputs, not probabilities.

`make eval` runs the ablation below and writes [evals/results](evals/results). The numbers come from a 16-query development set written by the same author as the corpus, so they are optimistic and are not holdout results.

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Tokenizer, BM25, dense search, RRF and the hybrid searcher. |
| `src/faultgraph/evaluation` | Metrics and the retrieval ablation runner. |
| `src/faultgraph/scenarios` | Simulator contracts. The engine arrives in M3. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces. |
| `src/faultgraph/storage` | SQLite connection and SQL migrations. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend. |
| `data` | The corpus: [source allowlist](data/sources.yaml), runbooks and reference documents. |
| `evals/datasets` | Queries and relevance judgments. |
| `evals/results` | Measured results, with the index version and commit they came from. |
| `docs` | [Decisions](docs/DECISIONS.md), [ADRs](docs/adr) and the original project guide. |

Domain terms are defined in [GLOSSARY.md](GLOSSARY.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0 | Bootstrap | Done |
| M1 | Corpus | Done |
| M2 | Hybrid retrieval | In review |
| M3 | Simulated Cloud Sandbox | Not started |
| M4 | Investigator | Not started |
| M5 | API and jobs | Not started |
| M6 | Interface | Not started |
| M7 | Evaluation | Not started |
| M8 | Real AWS | Not started |
| M9 | Public demo | Not started |

## License

MIT
