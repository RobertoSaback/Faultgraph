# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M3 (simulated Cloud Sandbox). Hybrid retrieval is measured on the project corpus, and a deterministic simulator now produces the orders, queue activity, failures and metrics of a Scenario Run behind a virtual clock. The investigator is not built yet.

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
curl -X POST localhost:8000/api/v1/retrieval/search \
  -H 'content-type: application/json' \
  -d '{"query": "Would increasing the worker timeout fix this?"}'
```

The response carries every stage: the BM25 and dense lists, each candidate's rank in each, its fused score, its position before and after reranking, and per-stage timings. Scores are raw model outputs, not probabilities.

`make eval` runs the ablation below and writes [evals/results](evals/results). The numbers come from a 16-query development set written by the same author as the corpus, so they are optimistic and are not holdout results.

## Cloud Sandbox

A Scenario Run is one simulated execution of the order backend. The whole run is computed when it is created, by a discrete-event simulation that is a pure function of its configuration; the API then reveals only what happened at or before the run's virtual clock.

```bash
curl -c jar -X POST localhost:8000/api/v1/sessions
curl -b jar -X POST localhost:8000/api/v1/scenarios/runs \
  -H 'content-type: application/json' -d '{"preset_id": "lambda-timeout"}'
curl -b jar localhost:8000/api/v1/scenarios/runs/<scenario_run_id>/events
```

- Four Presets ship in `data/scenarios/presets`: Healthy, SQS Backlog, Lambda Timeout and Insufficient Evidence. A custom configuration can be sent as `config` instead of `preset_id`; every control has a hard limit.
- The clock runs at 10x by default and can be paused, resumed, advanced or set to 1x, 5x, 10x or 30x. Controls carry an `expected_revision`; a reset cancels the run and starts a new one.
- A run belongs to the anonymous session that created it. Another session gets `404` for it.
- What was injected (the Answer Key and, for a Preset, its configuration) is stored in a separate table and is not returned by any route.

The model is one order per message and one message per invocation on a Standard queue with a redrive policy. It does not model batching, cold starts, throttling or event source scaling.

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Tokenizer, BM25, dense search, RRF and the hybrid searcher. |
| `src/faultgraph/evaluation` | Metrics and the retrieval ablation runner. |
| `src/faultgraph/scenarios` | Discrete-event engine, virtual clock, Presets and topology. Pure: no I/O besides reading preset files. |
| `src/faultgraph/application` | Use cases: sessions and Scenario Runs. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces, and the simulated telemetry provider. |
| `src/faultgraph/storage` | SQLite connection, SQL migrations and the Scenario Run store. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend. |
| `data` | The corpus ([source allowlist](data/sources.yaml), runbooks, reference documents) and the Preset catalogue. |
| `evals/datasets` | Queries and relevance judgments. |
| `evals/results` | Measured results, with the index version and commit they came from. |
| `docs` | [Decisions](docs/DECISIONS.md), [ADRs](docs/adr) and the original project guide. |

Domain terms are defined in [GLOSSARY.md](GLOSSARY.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0 | Bootstrap | Done |
| M1 | Corpus | Done |
| M2 | Hybrid retrieval | Done |
| M3 | Simulated Cloud Sandbox | In review |
| M4 | Investigator | Not started |
| M5 | API and jobs | Not started |
| M6 | Interface | Not started |
| M7 | Evaluation | Not started |
| M8 | Real AWS | Not started |
| M9 | Public demo | Not started |

## License

MIT
