# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestone M4 (investigator). An evidence-bound agent answers questions about a Scenario Run and about the corpus from the command line, with Citations, abstention and bounded budgets. It has no HTTP route or interface yet.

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
| `src/faultgraph/application` | Use cases: sessions, Scenario Runs and command-line Investigations. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces, the simulated telemetry provider, and the Ollama and stub models. |
| `src/faultgraph/storage` | SQLite connection, SQL migrations and the Scenario Run store. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend. |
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
| M4 | Investigator | In review |
| M5 | API and jobs | Not started |
| M6 | Interface | Not started |
| M7 | Evaluation | Not started |
| M8 | Real AWS | Not started |
| M9 | Public demo | Not started |

## License

MIT
