# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M0 (bootstrap). The API answers health checks and the frontend is an empty shell. Retrieval, the simulator and the investigator are not built yet.

## Run it locally

Requires [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and optionally Docker.

```bash
make setup   # install dependencies
make dev     # API on :8000, frontend on :3000
make check   # lint, type checks and tests
```

With Docker instead:

```bash
make up      # http://127.0.0.1:3000
make down
```

Nothing here calls AWS or any paid service.

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/retrieval` | Retrieval contracts. Ranking arrives in M2. |
| `src/faultgraph/scenarios` | Simulator contracts. The engine arrives in M3. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces. |
| `src/faultgraph/storage` | SQLite connection and SQL migrations. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend. |
| `docs` | [Decisions](docs/DECISIONS.md), [ADRs](docs/adr) and the original project guide. |

Domain terms are defined in [GLOSSARY.md](GLOSSARY.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0 | Bootstrap | In review |
| M1 | Corpus | Not started |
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
