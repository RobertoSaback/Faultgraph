# FaultGraph

[![CI](https://github.com/RobertoSaback/Faultgraph/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/RobertoSaback/Faultgraph/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Evidence-driven incident investigation with a constrained LangGraph workflow, hybrid retrieval and a published evaluation.

FaultGraph explores how a language model can help investigate infrastructure failures without being given authority over what to look at, what counts as evidence, or whether there is enough of it. Code plans the investigation, collects telemetry through read-only tools, decides whether the Evidence supports the kind of answer asked for, and checks the draft a model writes. Every statement cites Evidence a reader can open; when the Evidence is not enough, the answer says what is missing instead of guessing.

It observes a **simulated** order-processing backend (SQS, Lambda, DynamoDB, S3, modelled by a discrete-event simulation) and a **replay** of a real incident recorded once in a dedicated AWS account. It does not connect to, monitor or change any live infrastructure.

**Status:** complete as a portfolio project (milestones M0 to M9). Live demo: **<https://faultgraph.robertosaback.dev>**, answering with Claude Haiku 5.5 from Evidence that code collects.

![Overview with an answered investigation](docs/screenshots/m6-overview.png)

**Read next:** [Architecture](docs/ARCHITECTURE.md) · [Orchestration](docs/ORCHESTRATION.md) · [Evaluation](docs/EVALUATION.md) · [Threat model](docs/THREAT_MODEL.md) · [Security](SECURITY.md) · [Using it](docs/USAGE.md) · [Decisions](docs/DECISIONS.md) · [Walkthrough](docs/TECHNICAL_WALKTHROUGH.md)

## The problem

During an incident, the questions are concrete ("why are orders stuck?") and the evidence is scattered across metrics, logs, queue state, deployments and runbooks. A language model is good at reading and summarising that, and bad at knowing when it does not have enough to go on. An assistant that answers fluently from too little evidence is worse than none.

FaultGraph is an experiment in one way to split the work: **rules decide, models write** ([ADR 0015](docs/adr/0015-rules-decide-models-write.md)).

## Architecture at a glance

```mermaid
flowchart LR
  browser([Browser]) -- HTTPS --> caddy[Caddy]
  caddy --> web[Next.js]
  caddy -- /api --> api[FastAPI<br/>sessions, quotas,<br/>Scenario Runs, SSE]
  api --> db[(SQLite)]
  worker[Worker<br/>LangGraph investigator] --> db
  worker --> retrieval[BM25 + dense + RRF<br/>+ cross-encoder]
  worker --> tools[5 read-only<br/>telemetry tools]
  worker -. bounded calls .-> llm[(Claude API)]
```

A modular monolith in two processes on one host: the API never runs an Investigation, it queues one; the worker claims it under a lease and streams each step as an event. Details, including component boundaries enforced by tests: [ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Agent orchestration

```mermaid
flowchart LR
  authorize --> rewrite --> plan --> collect --> assemble --> gate
  gate -->|recoverable| repair --> collect
  gate -->|sufficient or partial| generate --> verify --> finalize
  plan -->|scope missing| clarification --> finalize
  plan -->|unsupported| abstain
  gate -->|insufficient| abstain --> finalize
  verify -->|nothing to state| abstain
```

- **A model writes two objects**: the classification of the question (rewrite) and a draft answer from Evidence already collected. It chooses no tool and no next step.
- **Everything else is code**: the plan, five read-only tools scoped to the visitor's session and the moment the question was asked, a Quality Gate that decides whether the Evidence suffices and can forbid naming a cause, a bounded corrective loop, and verification.
- **Verification** removes a claim that cites Evidence that was not shown or states a number absent from it, and downgrades document-only Findings to Hypotheses. It checks Citations and numbers; it does **not** establish that a sentence follows from its Evidence.
- **Budgets**: 8 model calls, 6 tool calls, 2 corrective attempts and a deadline per Investigation. Without a model, or when its budget runs out, the answer is built from computed facts and says so.
- **Terminal statuses**: `answered`, `partial`, `insufficient_evidence`, `needs_clarification`, `failed`, `cancelled`.

Node by node, with state, routing conditions and failure handling: [ORCHESTRATION.md](docs/ORCHESTRATION.md).

## Key engineering decisions

| Decision | Why | Record |
|---|---|---|
| A constrained workflow, not autonomous agents | Answers that are bounded, reproducible and comparable across runs | [ADR 0006](docs/adr/0006-modular-monolith-single-agent-graph.md), [ADR 0015](docs/adr/0015-rules-decide-models-write.md) |
| Abstention and partial answers as normal outcomes | An operator needs to know what is missing, not a fluent guess | [ADR 0004](docs/adr/0004-quality-gate-abstention-retry-budget.md) |
| Documents through retrieval, telemetry through typed tools | Numbers come from tools, not from text the model paraphrases | [ADR 0003](docs/adr/0003-documents-by-rag-telemetry-by-tools.md) |
| AWS only through sanitised replays | Real data without exposing an account to visitors | [ADR 0016](docs/adr/0016-aws-through-replays-only.md) |
| Durable jobs in SQLite: leases, idempotency, atomic quotas | One host and low write rates; no broker to run | [ADR 0005](docs/adr/0005-at-least-once-with-idempotency.md), [ADR 0012](docs/adr/0012-plain-sqlite-no-orm.md) |
| Read-only agent; remediation is for people | The system recommends; it never acts | [ADR 0008](docs/adr/0008-read-only-agent-human-remediation.md) |

Trade-offs and when each choice would stop fitting: [ARCHITECTURE.md](docs/ARCHITECTURE.md#why-this-shape). Every decision, small or large, is indexed in [DECISIONS.md](docs/DECISIONS.md).

## Evaluation and reliability

Retrieval and the investigator are measured on development sets and on holdout sets written by a separate model session that never saw the code. Configurations were frozen before the holdout ran. **All cases and labels were written by language models; none has been reviewed by a person.**

| | Development | Holdout |
|---|---|---|
| Retrieval nDCG@10, hybrid with reranking (in use) | 0.810 | 0.694 (0.621 to 0.762) |
| Retrieval nDCG@10, dense search alone | 0.790 | 0.710 |
| Investigator cases ending in an expected status (Claude Haiku 5.5) | 17 of 18 | 12 of 16 |
| Expected facts stated | 14 of 14 | 21 of 24 |
| Citations of Evidence that does not exist | 0 | 0 |
| Claims without a Citation | 1 | 1 |

What the numbers say, including what failed:

- **The holdout does not show hybrid retrieval with reranking beating dense search alone**, which is about twenty times faster. The reranker stays because the Quality Gate uses its scores; the question is open.
- **A relevance threshold on the reranker's score does not separate unanswerable questions** on the holdout.
- **The investigator's failures**: `answered` where the Evidence supports only part of the question, and a question about documents treated as an incident.
- **No answer cited Evidence that does not exist**, including when a tampered runbook reached the Evidence. That is a mechanical check, not a measure of whether answers are correct.

Methodology, reproducibility gaps and a proposal for semantic verification: [EVALUATION.md](docs/EVALUATION.md). Per-case results: [evals/results](evals/results/README.md).

## Security and privacy

The public demo is anonymous, so the design assumes every visitor may be hostile and every model output may be wrong.

- Sessions are isolated; another session's resources answer `404`. Cross-site writes are refused.
- Cost and load are bounded per Investigation, per session, per client and per day, with daily totals counted atomically in the database. Refusals are `429` or `503` with `Retry-After`.
- The model has no tools and no control flow; its output is schema-validated and checked. The investigator cannot import the store of what was injected into a simulation.
- The demo cannot reach AWS: no live provider exists, and the `public-demo` Profile refuses AWS settings.
- Visitor data is deleted an hour after a session expires; client addresses are never stored.
- CI scans the full Git history for secrets and audits dependencies.

[SECURITY.md](SECURITY.md) for boundaries, secret handling and reporting; [THREAT_MODEL.md](docs/THREAT_MODEL.md) for the threat register, including what is only partly mitigated.

## Quick start

Requires [uv](https://docs.astral.sh/uv/), Node 24 with pnpm, and optionally Docker.

```bash
make setup   # Python and frontend dependencies, with local models (CPU-only PyTorch)
make dev     # build the index, then API on :8000, a worker and the frontend on :3000
```

Open http://127.0.0.1:3000. Nothing here calls a paid service: without a model configured, answers are assembled from computed facts. To have a model write them, set `FAULTGRAPH_LLM_PROVIDER=ollama` (local) or `anthropic` with `FAULTGRAPH_ANTHROPIC_API_KEY` (paid). The first run downloads two small open models from Hugging Face.

With Docker: `make up` (no models in that image, so search is lexical and says so) or `make demo-up` for the public-demo stack at https://localhost:8443.

From the command line:

```bash
uv run faultgraph investigate "Why are customer orders not being processed?" --preset lambda-timeout --at 180
```

The interface, the HTTP API and more examples: [docs/USAGE.md](docs/USAGE.md). Deploying the demo: [deploy/README.md](deploy/README.md).

## Testing

```bash
make check            # ruff, mypy, eslint, tsc, pytest and vitest; no network, no model, no key
make e2e              # browser tests against a running stack (needs Chrome)
make terraform-check  # format and validate the AWS lab's Terraform; no credentials, no AWS call
make scan-secrets     # gitleaks over the whole history, in Docker
make audit            # known vulnerabilities in locked dependencies
```

The pytest suite covers the API contract, session isolation, quotas under concurrency, admission limits, worker leases and cancellation, the investigator's paths (budgets, invalid model output, spent deadline, corrective-loop bounds, fallbacks) and Replay sanitisation, with fake models and temporary databases. Model quality is measured separately by `make eval*` ([EVALUATION.md](docs/EVALUATION.md)).

## Repository layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Tokenizer, BM25, dense search, RRF and the hybrid searcher. |
| `src/faultgraph/agent` | The investigator: graph, planner, tools, Signals, Quality Gate and verification. |
| `src/faultgraph/application` | Use cases: sessions, Scenario Runs, Investigations as jobs, the worker. |
| `src/faultgraph/scenarios` | Discrete-event engine, virtual clock, Presets, Replays. |
| `src/faultgraph/providers` | LLM and telemetry interfaces; Anthropic, Ollama and stub models; stored telemetry. |
| `src/faultgraph/storage` | SQLite connection, migrations, stores, the quota ledger. |
| `src/faultgraph/api` | FastAPI application, admission control, error shape. |
| `src/faultgraph/evaluation` | Metrics and the retrieval and investigator runners. |
| `src/faultgraph/lab` | Operator tools for the AWS lab, including the Replay exporter and its sanitiser. |
| `apps/web` | Next.js frontend and its browser tests. |
| `data` | The corpus (six runbooks, two reference documents), Presets and the AWS Replay. |
| `evals` | Datasets, fixtures, published results and the human-review workflow. |
| `infra` | The AWS lab in Terraform ([how it was run](infra/README.md)). |
| `deploy` | Dockerfiles, the demo's Compose file and Caddyfile, [the demo runbook](deploy/README.md). |
| `docs` | Architecture, orchestration, evaluation, threat model, decisions and ADRs. |

## Limitations

- Verification is lexical: Citations and numbers, not meaning.
- The evaluation sets are small and entirely model-written.
- The planner is fixed; questions it does not anticipate are answered less well, and this shows in the holdout.
- The simulated backend models one order per message on a Standard queue with a redrive policy; it does not model batching, cold starts, throttling or event source scaling.
- The corpus is eight documents written for this project; official AWS documentation is not indexed until its terms are reviewed.
- One host, one API process, one Investigation at a time in the demo; no external monitoring.
- Not built: incident history, cost views, settings, follow-up questions within a conversation.

## Future work

Human review of the evaluation labels and a larger holdout weighted towards partial and unanswerable questions; a gate check for whether the specific question can be answered from the Evidence; a semantic check of claims, measured against human judgements before it is trusted; monitoring and alerting for the demo. See [EVALUATION.md](docs/EVALUATION.md#next) and the open questions in [DECISIONS.md](docs/DECISIONS.md).

## Technical documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](docs/ARCHITECTURE.md) | Context, containers, components, data flow, retrieval, trust boundaries, scalability, trade-offs |
| [ORCHESTRATION.md](docs/ORCHESTRATION.md) | Job lifecycle, the graph node by node, state, gate, verification, budgets, failures |
| [EVALUATION.md](docs/EVALUATION.md) | What is and is not measured, provenance, reproducibility, results, semantic verification proposal |
| [THREAT_MODEL.md](docs/THREAT_MODEL.md) | Assets, actors, boundaries, threat register with status and tests |
| [SECURITY.md](SECURITY.md) | Supported deployments, protections, secret handling, privacy, reporting |
| [USAGE.md](docs/USAGE.md) | Interface tour, CLI, HTTP API with examples |
| [deploy/README.md](deploy/README.md) | The public demo: measurements, limits, data kept, operation |
| [infra/README.md](infra/README.md) | The AWS lab and what its one session showed |
| [DECISIONS.md](docs/DECISIONS.md) and [adr/](docs/adr) | Every decision, with full records for the hard-to-reverse ones |
| [GLOSSARY.md](GLOSSARY.md) | Domain terms |
| [TECHNICAL_WALKTHROUGH.md](docs/TECHNICAL_WALKTHROUGH.md) | A guided tour for a technical conversation |

`docs/FAULTGRAPH_MASTER_GUIDE.md` is the original project specification, in Portuguese, kept as a historical reference ([D-02](docs/DECISIONS.md)).

## License

[MIT](LICENSE)
