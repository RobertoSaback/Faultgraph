# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M6 (interface). The whole flow works in a browser: run an incident, watch its telemetry, ask the investigator, open the evidence, inspect the trace and the retrieval ranking.

![Overview with an answered investigation](docs/screenshots/m6-overview.png)

## Run it locally

Requires [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and optionally Docker.

```bash
make setup   # install dependencies, including local models (CPU-only PyTorch)
make dev     # build the index, then API on :8000, a worker and frontend on :3000
make check   # lint, type checks and tests
make e2e     # browser tests against the running stack (needs Chrome)
```

With Docker instead:

```bash
make up      # http://127.0.0.1:3000
make down
```

Nothing here calls AWS or any paid service. The first run downloads two small open models from Hugging Face. The Docker image carries no models yet, so search inside it is lexical-only and says so.

## Interface

Open http://127.0.0.1:3000 after `make dev` or `make up`.

- **Overview**: the order backend as a diagram, every metric on one time axis, and the event feed. The state of each resource is computed from its last three samples. The part of the run the clock has not reached, and telemetry a run withholds, is hatched instead of drawn as zero.
- **Scenario Lab**: the four Presets and a builder for a custom incident, with the limits the API declares.
- **Investigator**: a panel that stays open across pages. It shows each step as it is decided, then the answer with numbered Citations. A Citation opens the Evidence as it was given to the investigator.
- **Retrieval Lab**: one query, with the BM25, dense, fused and final rankings side by side and the time each stage took.
- **Agent Traces**: the decisions, tool calls and Quality Gate checks of each Investigation.
- **Knowledge Base**: the indexed Sources and their Chunks.

The clock controls (pause, speed, skip, reset) sit in the header of every page. The interface follows the system's light or dark setting and works on a phone.

Not built yet: Incidents, Evaluations, FinOps and Settings pages, follow-up questions within a conversation, and interface actions requested by the agent. In Docker the worker has no models, so answers there are assembled from computed facts and say so.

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

`make eval` runs the ablation (E0 to E3, and E4 with `--rewrite`) and writes the [latest report](evals/results/dev-v0/report.md). The numbers come from a 16-query development set written by the same author as the corpus, so they are optimistic and are not holdout results.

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

## Investigator

```bash
uv run faultgraph investigate "Why are customer orders not being processed?" --preset lambda-timeout --at 180
```

This creates a Scenario Run of the preset, moves its clock to the given virtual second and asks the question. Without `--preset` the question is answered from the corpus alone. Set `FAULTGRAPH_LLM_PROVIDER=ollama` to have a local model write the answer; without a model the investigator still answers, from facts it computes itself.

The investigator is a LangGraph graph with a closed path:

```
authorize > rewrite > plan > collect > assemble > gate > generate > verify > finalize
                                ^                   |
                                +----- repair <-----+      (also: clarification, abstain)
```

- **A model writes two objects**: the rewrite of the question (its intent) and the draft of the answer. Everything else is code. See [ADR 0015](docs/adr/0015-rules-decide-models-write.md).
- **Telemetry comes through five read-only tools**, validated against a catalogue and the scope the server authorised. The package cannot import the simulator or the database, so the Answer Key is out of its reach.
- **Signals**: code computes facts from the Observations (error counts, queue growth, error codes in logs). They feed the Quality Gate, are handed to the model, and become the answer when no model output survives.
- **Quality Gate**: rules decide whether the Evidence supports the kind of answer asked for. Errors with no log record that shows how invocations fail give a partial answer that names no cause. Observed error codes trigger a corrective document search.
- **Verification**: a claim that cites Evidence that was not shown, or states a number absent from the Evidence it cites, is removed. A Finding backed only by documents becomes a Hypothesis, except in knowledge questions.
- **Budgets**: 8 model calls, 6 tool calls, 2 corrective attempts and a deadline per Investigation.

Terminal statuses: `answered`, `partial`, `insufficient_evidence`, `needs_clarification`, `failed`.

### Over HTTP

```bash
curl -b jar -X POST localhost:8000/api/v1/investigations -H 'content-type: application/json' \
  -d '{"question": "Why is the queue growing?", "scenario_run_id": "<scenario_run_id>"}'
curl -b jar -N localhost:8000/api/v1/investigations/<investigation_id>/events/stream
curl -b jar localhost:8000/api/v1/investigations/<investigation_id>
```

- `POST /investigations` answers `202` at once. It freezes what may be observed (the Scenario Run up to its clock at that moment) and reserves quota in the same transaction. An `Idempotency-Key` header makes a retry return the first Investigation.
- A **worker** (`make worker`, or the `worker` container) claims queued Investigations under a lease with a random token and renews it with a heartbeat. Every write names the token. If a worker dies, its Investigation is marked failed when the lease expires; it is not retried on its own.
- **Events** are stored first and then served, as server-sent events resumable with `Last-Event-ID` or by polling `/events?after_seq=`. They carry the decision of each step, never prompts or model reasoning.
- **Cancellation** (`POST .../cancel`) is idempotent. A queued Investigation is cancelled at once; a running one within a heartbeat, aborting a model call in flight. Quota is not refunded.
- Resetting a Scenario Run cancels its Investigations in progress and keeps the finished ones.
- Other routes: `GET /investigations`, `.../trace`, `.../evidence/{evidence_id}`. Another session gets `404` for all of them.
- Limits per day: 5 Investigations per session and 20 in total by default, 10 queued at a time, 2 running at a time.

### Measured behaviour

`make eval-agent` runs [ten fixed cases](evals/datasets/agent-dev-v0) with `qwen3:4b` on a CPU. [Latest run](evals/results/agent-dev-v0/report.md): all ten ended in the expected status, the four cases that should not be answered were declined, no Citation pointed at missing Evidence, and the case with withheld logs named no failure mode. A case with a model-written answer took 64 to 110 seconds.

What this does not show:

- The cases were written by the author of the investigator and check behaviour, not correctness. No case has a reference answer.
- Verification removed none of the 33 claims, and it only checks Citations and numbers. In the backlog case the model's summary said arrivals "increased" while the Evidence shows a steady rate, and that passed. A sentence that misreads its Evidence is not caught yet.
- Query rewriting made retrieval worse when measured: E4 reached Recall@10 0.781 against 0.890 for E3 on [dev-v0](evals/results/dev-v0/report.md). The investigator therefore searches documents with the question as asked.

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Tokenizer, BM25, dense search, RRF and the hybrid searcher. |
| `src/faultgraph/evaluation` | Metrics and the retrieval ablation runner. |
| `src/faultgraph/scenarios` | Discrete-event engine, virtual clock, Presets and topology. Pure: no I/O besides reading preset files. |
| `src/faultgraph/agent` | The investigator: graph, planner, tools, Signals, Quality Gate and verification. |
| `src/faultgraph/application` | Use cases: sessions, Scenario Runs, Investigations as jobs and the worker. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces, the simulated telemetry provider, and the Ollama and stub models. |
| `src/faultgraph/storage` | SQLite connection, SQL migrations, and the Scenario Run and Investigation stores. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend: pages in `app`, shared state and components in `components`, API client and generated types in `lib`, browser tests in `e2e`. |
| `data` | The corpus ([source allowlist](data/sources.yaml), runbooks, reference documents) and the Preset catalogue. |
| `evals/datasets` | Retrieval queries with relevance judgments, and investigator cases. |
| `evals/results` | Measured results, with the index version and commit they came from. |
| `docs` | [Decisions](docs/DECISIONS.md), [ADRs](docs/adr) and the original project guide. |

Domain terms are defined in [GLOSSARY.md](GLOSSARY.md).

## Milestones

| | Milestone | State |
|---|---|---|
| M0 | Bootstrap | Done |
| M1 | Corpus | Done |
| M2 | Hybrid retrieval | Done |
| M3 | Simulated Cloud Sandbox | Done |
| M4 | Investigator | Done |
| M5 | API and jobs | Done |
| M6 | Interface | In review |
| M7 | Evaluation | Not started |
| M8 | Real AWS | Not started |
| M9 | Public demo | Not started |

## License

MIT
