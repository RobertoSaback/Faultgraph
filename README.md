# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M1 (corpus). The project corpus is chunked into a versioned index bundle and served by the API. Retrieval, the simulator and the investigator are not built yet.

## Run it locally

Requires [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and optionally Docker.

```bash
make setup   # install dependencies
make dev     # build the index, then API on :8000 and frontend on :3000
make check   # lint, type checks and tests
```

With Docker instead:

```bash
make up      # http://127.0.0.1:3000
make down
```

Nothing here calls AWS or any paid service.

## Corpus

The corpus holds only documents written for this project: six runbooks and two reference documents about the Cloud Sandbox. Official AWS documentation is listed in the allowlist but disabled until its terms are reviewed.

```bash
make index                                                   # build the bundle
curl localhost:8000/api/v1/knowledge/sources                 # what is indexed
curl "localhost:8000/api/v1/knowledge/chunks?source_id=runbook-sqs-backlog"
```

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Retrieval contracts. Ranking arrives in M2. |
| `src/faultgraph/scenarios` | Simulator contracts. The engine arrives in M3. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces. |
| `src/faultgraph/storage` | SQLite connection and SQL migrations. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend. |
| `data` | The corpus: [source allowlist](data/sources.yaml), runbooks and reference documents. |
| `evals/datasets` | Queries and relevance judgments. |
| `docs` | [Decisions](docs/DECISIONS.md), [ADRs](docs/adr) and the original project guide. |

Domain terms are defined in [GLOSSARY.md](GLOSSARY.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0 | Bootstrap | Done |
| M1 | Corpus | In review |
| M2 | Hybrid retrieval | Not started |
| M3 | Simulated Cloud Sandbox | Not started |
| M4 | Investigator | Not started |
| M5 | API and jobs | Not started |
| M6 | Interface | Not started |
| M7 | Evaluation | Not started |
| M8 | Real AWS | Not started |
| M9 | Public demo | Not started |

## License

MIT
