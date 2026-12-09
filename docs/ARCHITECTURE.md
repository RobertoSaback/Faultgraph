# Architecture

How FaultGraph is put together, why, and where it stops being the right shape. The agent's own control flow is in [ORCHESTRATION.md](ORCHESTRATION.md); threats and their status are in [THREAT_MODEL.md](THREAT_MODEL.md). Decisions are indexed in [DECISIONS.md](DECISIONS.md), with full records for the hard-to-reverse ones in [adr/](adr/).

## Problem and requirements

An operator looking at a failing queue-based backend asks "why are orders not being processed?". A language model can help read telemetry and runbooks, but it should not be the thing that decides what to look at, what counts as evidence, or whether there is enough of it. FaultGraph is an experiment in that split.

Requirements the design follows:

- Every statement in an answer points to Evidence a reader can open, and the system says when it does not know.
- The investigation is bounded: in model calls, tool calls, corrective attempts and time.
- It can be shown to anyone through a browser, at a cost of a few dollars a month, without exposing a cloud account.
- Retrieval and the investigator are measured, and the measurements are kept with the code.

Non-goals: monitoring a real production system, taking remediation actions, multi-tenant accounts.

## System context

```mermaid
flowchart LR
  visitor([Visitor in a browser])
  operator([Operator])
  fg[FaultGraph<br/>one host, Docker Compose]
  claude[(Claude API<br/>optional)]
  hf[(Hugging Face<br/>models, at build time)]
  aws[(Dedicated AWS lab account<br/>destroyed after use)]

  visitor -- HTTPS --> fg
  fg -- question + Evidence pack --> claude
  hf -. pinned revisions, image build only .-> fg
  operator -- Terraform, smoke orders --> aws
  operator -- exports a sanitised Replay, commits it --> fg
```

FaultGraph has no live connection to AWS. The AWS lab was deployed once, exercised, exported to a Replay and destroyed; the application only reads the Replay that ships with it ([ADR 0016](adr/0016-aws-through-replays-only.md)). Language-model inference is the only call that leaves the host at run time, and only when a provider is configured.

## Containers

```mermaid
flowchart TB
  subgraph host[Public host]
    proxy[Caddy<br/>TLS, security headers, 64 KB bodies]
    web[Next.js frontend]
    api[FastAPI API<br/>one process]
    worker[Worker<br/>LangGraph investigator]
    db[(SQLite, WAL)]
    files[[Image files:<br/>index bundle, models,<br/>Presets, Replays, eval results]]
  end
  proxy -- "/api/*" --> api
  proxy -- "everything else" --> web
  api --> db
  worker --> db
  api --> files
  worker --> files
  worker -- "only process with the key" --> llm[(Claude API)]
```

| Container | Responsibility | Notes |
|---|---|---|
| `proxy` | TLS, headers, body cap, routing | The only container with published ports. `/api/*` goes straight to the API so server-sent events are not buffered. |
| `web` | Pages: Overview, Scenario Lab, Investigator panel, Retrieval Lab, Agent Traces, Evaluations, Knowledge Base | Calls the API; holds no state of its own. |
| `api` | Sessions, Scenario Runs, admission control, queueing Investigations, events (SSE and polling), Retrieval Lab, read-only knowledge and evaluation routes | Never runs an Investigation. Runs as one process: in-memory rate limits depend on it. |
| `worker` | Claims queued Investigations under a lease, runs the investigator, writes events and the answer; retention of expired sessions | The only process that holds the model key ([D-98](DECISIONS.md)). |
| SQLite | Sessions, Scenario Runs and their telemetry, Investigations, events, Evidence, quota counters | Disposable in the demo ([D-92](DECISIONS.md)). |

The application containers run with a read-only root filesystem, no Linux capabilities, `no-new-privileges`, and memory, CPU and process limits ([D-91](DECISIONS.md)). Only the database volume is writable.

## Components

The Python package is a modular monolith ([ADR 0006](adr/0006-modular-monolith-single-agent-graph.md)). Dependencies point inwards, and `tests/unit/test_layering.py` fails the build when a package imports something its layer forbids.

```mermaid
flowchart TB
  api[api<br/>routes, admission, errors] --> application
  cli[cli] --> application
  application[application<br/>sessions, runs, jobs, worker] --> agent
  application --> storage[storage<br/>SQL, migrations, quota ledger]
  application --> scenarios
  agent[agent<br/>graph, planner, tools, signals,<br/>gate, verify, prompts] --> providers
  agent --> retrieval
  providers[providers<br/>LLM and telemetry interfaces,<br/>Anthropic, Ollama, stored telemetry] --> domain
  retrieval[retrieval<br/>BM25, dense, RRF, rerank] --> domain
  scenarios[scenarios<br/>discrete-event engine, clock,<br/>Presets, Replays] --> domain
  ingestion[ingestion<br/>allowlist, parse, chunk, bundle] --> retrieval
  lab[lab<br/>operator tools for AWS] --> scenarios
  domain[domain<br/>models, enums, settings]
```

Two boundaries are enforced by that test rather than by convention:

- **`agent` cannot import `scenarios` or `storage`.** The Answer Key of a simulated incident (what was injected) lives in a table only `scenarios` and `storage` touch. The investigator reaches telemetry only through a provider interface scoped to one session, one Scenario Run and a frozen point of its clock.
- **`lab` touches no session, run or answer.** The AWS exporter reads AWS and writes files; it cannot reach anything a visitor created.

## Data flow of one question

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant D as SQLite
  participant W as Worker
  participant M as Claude API

  B->>A: POST /investigations (cookie, question, run id)
  A->>D: one transaction: check quotas, freeze the run's clock,<br/>insert queued Investigation, reserve quota
  A-->>B: 202 with status and events URLs
  B->>A: GET .../events/stream (SSE)
  W->>D: claim the oldest queued one under a lease token
  loop each graph step
    W->>M: (rewrite, generate only) bounded structured call
    W->>D: append event, renew lease (heartbeat)
    A-->>B: event frames, read from the table
  end
  W->>D: terminal write, conditional on the lease token
  A-->>B: terminal event, stream ends
```

The API answers `202` at once; nothing about an Investigation happens inside the HTTP request. Events are stored first and served from the table, so a client that reconnects with `Last-Event-ID` gets exactly what it missed, and polling `/events` gives the same sequence ([ADR 0007](adr/0007-polling-and-sse-before-websockets.md)).

## Retrieval pipeline

```mermaid
flowchart LR
  q[query] --> bm25[BM25<br/>top 40]
  q --> dense[Dense, BGE small<br/>top 40]
  bm25 --> rrf[Reciprocal Rank Fusion<br/>k = 60, top 40]
  dense --> rrf
  rrf --> rerank[Cross-encoder MiniLM<br/>first 25]
  rerank --> top[top 8]
```

- All of it runs in-process on CPU over NumPy arrays and `bm25s`; there is no search service ([ADR 0002](adr/0002-bm25s-numpy-app-side-fusion.md)). The corpus is eight project-written documents, 72 sections.
- Each stage degrades explicitly. Without the embedding model the search is lexical and the result says `dense_unavailable`; without the reranker, `reranker_unavailable`. The investigator passes these warnings to the answer's limitations.
- Model inference runs one call at a time per process ([D-89](DECISIONS.md)): each call already uses every core the container has.
- The investigator searches with the question as asked. Searching the rewrite's variants too was measured and ranked worse (E4, D-56), so the rewrite only classifies intent and names entities. Corrective searches add queries chosen by the Quality Gate from observed error codes; results of several queries are fused, keeping each chunk's best score. The Quality Gate uses the reranker's raw score as its relevance threshold.

What the measurements say about this pipeline, including that the holdout does not show it beating dense search alone, is in [EVALUATION.md](EVALUATION.md).

## Storage

SQLite in WAL mode, plain SQL, no ORM ([ADR 0012](adr/0012-plain-sqlite-no-orm.md)), with numbered migrations applied at start. Every state change of an Investigation is one short `BEGIN IMMEDIATE` transaction. Quota counters live in `quota_ledger`, keyed by scope and UTC day, and are read and incremented inside the transaction that creates the session, run or Investigation they count.

The index is a versioned bundle of files built offline (`make index-dense`) and baked into the image. It is derived data: rebuilding from `data/` gives the same `index_version` for the same inputs.

## Trust boundaries

| Boundary | What crosses it | Control |
|---|---|---|
| Internet to proxy | Any request | TLS, 64 KB body cap, security headers and CSP |
| Proxy to API | Visitor requests | Origin check on writes, session cookie (`HttpOnly`, `Secure`, `SameSite=Lax`), admission limits, input validation with hard bounds |
| Session to session | Nothing | Every query is scoped to the session; another session gets `404` |
| Investigator to telemetry | Read-only tool calls | A catalogue of five tools and known resources, scoped to the run and its frozen clock |
| Investigator to model | The question and a pack of Evidence | Fixed prompts with Evidence outside the system message, structured output validated against a schema, budgets |
| Model output to answer | A draft | Deterministic verification; the draft is never shown when nothing survives |
| AWS to repository | A Replay | Operator-run exporter with a field allow-list, pattern checks, checksums; refused at start if a forbidden pattern is found |

[THREAT_MODEL.md](THREAT_MODEL.md) lists the threats against each and what is not mitigated.

## Deployment

- **Local** (`make dev`): API, worker and frontend as processes, models from the local cache. Nothing calls a paid service unless `FAULTGRAPH_LLM_PROVIDER=anthropic` is set.
- **Compose** (`make up`): the same without models; search is lexical-only and says so.
- **Public demo** (`deploy/compose.demo.yml`): one VPS with 2 vCPU and 8 GB, HTTPS through Caddy, the `public-demo` Profile, which refuses to start with AWS telemetry enabled, real telemetry or a non-`https` origin. See [deploy/README.md](../deploy/README.md).

## Reliability

- **At-least-once work, exactly-one outcome.** A worker holds a lease with a random token and renews it with a heartbeat. Every write names the token, so a worker that lost its lease cannot overwrite what happened after. An Investigation whose lease expires is marked failed, not silently retried ([ADR 0005](adr/0005-at-least-once-with-idempotency.md)).
- **Idempotent creation.** An `Idempotency-Key` makes a retried `POST /investigations` return the first Investigation without reserving quota again.
- **Cancellation** is cooperative and idempotent: a queued Investigation is cancelled at once, a running one within a heartbeat, which also cancels a model call in flight.
- **Bounded termination.** The graph has no unbounded loop: the only cycle (repair to collect) is limited by the corrective-attempt budget, every model and tool call is refused once the deadline has passed, a spent deadline also stops corrective attempts, and LangGraph's recursion limit is a last stop. An unexpected exception becomes a `failed` answer with no draft.
- **Degraded modes** are reported, not hidden: no model, no dense index, no reranker, a source of telemetry withheld by the scenario.

## Scalability constraints

This is sized for a demo, and the limits are known:

| Constraint | Why it holds now | What would change it |
|---|---|---|
| One SQLite file, one writer at a time | A few writes per Investigation, short transactions, one host | Several API hosts, or write rates where `BEGIN IMMEDIATE` waits become visible: move to PostgreSQL, keeping the same SQL shape |
| One API process | In-memory rate limits and SSE counters assume it | More processes: move per-client limits to the database or a shared store, or to the edge |
| One worker, one Investigation at a time in the demo | CPU-bound retrieval; the model call is the slow part and is remote | More traffic: more workers; the lease protocol already allows it |
| Models in each process | The API process uses about 600 MB with them loaded | Many processes: a separate inference service |
| Polling SQLite for events | Each stream polls every 0.5 s; streams are capped | Hundreds of streams: push from the worker (LISTEN/NOTIFY with PostgreSQL, or a broker) |

## Why this shape

Each item: what was needed, the alternatives, the choice, and when to revisit. The ADRs hold the longer reasoning.

**LangGraph for the investigator** ([ADR 0006](adr/0006-modular-monolith-single-agent-graph.md)). Needed: an explicit graph of steps with typed state, conditional routing and a visible trace. Alternatives: a hand-written state machine; an agent framework where the model chooses tools in a loop. Chosen: LangGraph used as a state machine, with routing decided by code. Trade-off: a dependency for something a few hundred lines could do. Revisit if the graph needs features LangGraph makes awkward, or if it is never extended.

**A constrained workflow, not autonomous agents** ([ADR 0015](adr/0015-rules-decide-models-write.md), [ADR 0008](adr/0008-read-only-agent-human-remediation.md)). Needed: answers that are bounded, auditable and comparable across runs. Alternatives: a ReAct-style loop; several cooperating agents. Chosen: code plans, collects, judges sufficiency and verifies; a model writes two objects, the rewrite and the draft. Trade-off: questions the planner does not anticipate are answered less well, and that shows in the holdout. Revisit with evidence that a model-directed plan answers more holdout cases without more unsupported claims.

**Deterministic planning.** The plan is a function of the rewrite's intent and the catalogue, so the same question on the same snapshot collects the same Evidence. That makes failures reproducible and evaluations comparable. The cost is rigidity (open questions O-12 and O-13 in [DECISIONS.md](DECISIONS.md)).

**Hybrid retrieval with reranking** ([ADR 0002](adr/0002-bm25s-numpy-app-side-fusion.md)). Kept although the holdout does not show it ranking better than dense search alone, which is about twenty times faster, because the Quality Gate uses the reranker's scores. Open question O-11 records that this needs a larger holdout or corpus to settle.

**Abstention** ([ADR 0004](adr/0004-quality-gate-abstention-retry-budget.md)). An answer with `insufficient_evidence` or `partial` and a list of what is missing is more useful to an operator than a fluent guess, and it is the behaviour the evaluation rewards.

**SQLite** ([ADR 0012](adr/0012-plain-sqlite-no-orm.md)). One host, low write rates, a disposable database. Transactions with `BEGIN IMMEDIATE` give the atomic quota and lease semantics the job system needs. See the table above for when it stops fitting.

**A separate worker.** The API stays responsive while an Investigation takes seconds to minutes; the model key lives in one process; a crash of the worker is detected by its lease and does not take the API down.

**Docker Compose on one VPS** ([ADR 0011](adr/0011-public-vm-session-isolation.md)). A monthly cost cap of US$15, one operator, no need for orchestration across hosts. Kubernetes or a managed container service would add cost and operational surface without serving a requirement.

**A simulated backend and sanitised AWS replays** ([ADR 0010](adr/0010-independent-sandbox-three-providers.md), [ADR 0014](adr/0014-simulated-sandbox-until-m8.md), [ADR 0016](adr/0016-aws-through-replays-only.md)). A simulation gives controlled failures with a known cause, which is what an evaluation needs. A Replay of a real lab session shows the same investigator on real CloudWatch data. Neither exposes an account to visitors or costs anything at run time. The price: no claim about live infrastructure can be made.
