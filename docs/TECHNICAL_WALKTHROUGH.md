# Technical walkthrough

A guide for presenting FaultGraph in a technical conversation: what to say in 30 seconds, 2 minutes and 5 minutes, the decisions worth defending, the limits worth naming first, and answers to likely questions with pointers into the code. Everything here describes what is implemented; where something is not, it says so.

## 30 seconds

FaultGraph investigates failures in a simulated order-processing backend, and in a replay of a real incident recorded in AWS. You ask "why are orders not being processed?"; code decides what telemetry and runbooks to collect, whether that is enough evidence for the kind of answer asked, and verifies the draft a language model writes from it. Every statement cites Evidence you can open, and when the Evidence is not enough it says so instead of guessing. Retrieval and the investigator are measured on a holdout set, and the results, including what failed, are published with the code. It is live at <https://faultgraph.robertosaback.dev>.

## 2 minutes: the architecture

- **One modular monolith, two processes.** A FastAPI API takes requests and queues Investigations; a worker runs them. SQLite holds everything. Caddy terminates TLS. Docker Compose on one small VPS.
- **The investigator is a LangGraph graph with a closed path**: authorize, rewrite, plan, collect, assemble, gate, repair (bounded loop back to collect), generate, verify, finalize, with exits to clarification and abstention.
- **A model writes two objects**: the classification of the question and the draft answer. Planning, tool calls, the sufficiency decision and verification are code. The model never picks a tool or the next step.
- **Telemetry comes through five read-only tools**, scoped to the visitor's session, one Scenario Run, and the clock frozen at the moment the question was asked. The package that holds the investigator cannot import the store of what was injected into the simulation; a test enforces it.
- **Retrieval** is BM25 and dense search fused with reciprocal rank fusion, then a cross-encoder reranker, all in-process on CPU.
- **Jobs** are durable: a lease with a random token, a heartbeat, events stored before they are streamed over SSE, idempotent creation, cooperative cancellation.

Diagrams: [ARCHITECTURE.md](ARCHITECTURE.md), [ORCHESTRATION.md](ORCHESTRATION.md).

## 5 minutes: a demonstration

1. **Overview** with nothing running: "Run your first incident". Start the Lambda Timeout Preset. The diagram turns amber and red as the clock runs; the part of the run the clock has not reached is hatched, not drawn as zero.
2. **Ask** "Why are customer orders not being processed?". Watch the steps stream in. Point out the numbered Citations; open one to show the Evidence exactly as the model saw it.
3. **Agent Traces** for that Investigation: tool calls, the Quality Gate's checks and reason codes, whether a corrective search ran, the token count.
4. **Insufficient Evidence** Preset: the same question ends `partial`, names no cause, and lists the missing log record. This is the behaviour to emphasise.
5. **Retrieval Lab**: one query, BM25, dense, fused and reranked lists side by side with timings.
6. **Evaluations**: the holdout table, and the line that says hybrid retrieval did not beat dense alone. Then the failed cases.
7. (Optional) **The AWS Replay** in the Scenario Lab: the same investigator on 21 minutes of real CloudWatch telemetry.

## Five decisions worth defending

1. **Rules decide, models write** ([ADR 0015](adr/0015-rules-decide-models-write.md)). Bounded, reproducible, auditable. Cost: less flexibility on unanticipated questions, visible in the holdout.
2. **Abstention as a first-class outcome** ([ADR 0004](adr/0004-quality-gate-abstention-retry-budget.md)). `partial` and `insufficient_evidence` with a list of what is missing.
3. **Evaluation with a real holdout, published including failures.** Written by a separate session, run once on a frozen configuration, results kept with their commit and dataset fingerprint.
4. **AWS through replays only** ([ADR 0016](adr/0016-aws-through-replays-only.md)). Real telemetry without exposing an account; the public demo cannot reach AWS by construction.
5. **Durable jobs in SQLite** ([ADR 0005](adr/0005-at-least-once-with-idempotency.md), [ADR 0012](adr/0012-plain-sqlite-no-orm.md)). Leases, idempotency and atomic quotas without a broker, because one host and low write rates allow it.

## Security boundaries to name

- Sessions are isolated; another session gets `404` for everything.
- Cost is bounded at four levels: provider account, deployment per day, session per day, Investigation (calls, tokens, time).
- Anonymous abuse is bounded per client and in total; the client address is never stored.
- The model has no tools and no control flow; its output is data, validated and checked.
- AWS data is sanitised with a field allow-list and refused at start if anything forbidden is left.

## Limitations to raise before being asked

- **Verification is lexical.** It checks Citations and numbers, not whether a sentence follows from its Evidence.
- **The holdout is small and model-written.** 16 investigator cases and 27 retrieval queries; no person reviewed the labels.
- **The planner is rigid.** Two documented failure patterns come from it.
- **Hybrid retrieval with reranking is not shown to beat dense alone.**
- **The published investigator runs came from a tree with uncommitted changes**, and their manifests misstate cost as local. Both are recorded in [EVALUATION.md](EVALUATION.md#reproducibility).
- **Single host, single API process**, by design for a demo.

## What I would do next

1. Review the starter set of holdout cases by hand and measure agreement with the model-written labels; write a larger holdout weighted towards partial and unanswerable questions.
2. Add a Quality Gate check for whether the specific thing asked can be read from the Evidence (O-13), measured on the new holdout.
3. A semantic check of claims, evaluated against human judgements, behind a flag ([proposal](EVALUATION.md#semantic-verification-a-proposal)).
4. External uptime monitoring and an alert on the model falling back.
5. If traffic grew: PostgreSQL, per-client limits out of process memory, more workers.

## Likely questions

**Why LangGraph?**
I wanted an explicit state machine with typed state, conditional edges and a per-step trace, and LangGraph gives that without imposing a model-driven loop. Routing is a function of the state written by code (`route` in `agent/investigator.py` reads `next_node`). A hand-written loop would also work; the graph makes the structure visible and easy to test.

**Why not multiple autonomous agents?**
Nothing in the problem needs them. The steps are known; what varies is the evidence. Several agents would multiply model calls, make answers harder to bound and reproduce, and make evaluation noisier. ADR 0006 records it; the evaluation shows where the fixed planner falls short, which is the evidence I would want before changing it.

**What is the graph state?**
A `TypedDict` with the request and frozen observation context, a meter of budgets, the plan and what was already tried, collected Evidence and computed Signals, the gate decision, the draft, verified claims, and the trace. [ORCHESTRATION.md](ORCHESTRATION.md#state).

**How are conditional edges evaluated?**
Each deciding node writes `next_node`; one router function returns it, and `add_conditional_edges` maps it to the allowed targets. The decisions are code: for example the gate routes to `repair` only if the decision is `recoverable` and attempts and time are left.

**How does corrective retrieval work?**
When the gate sees, for example, error codes in logs that no document search covered, or errors without any log that shows how they fail, it returns `recoverable` with the next tools (in a fixed order) and a symptom query (for `TASK_TIMEOUT`, a query about worker timeouts). `repair` queues them, `collect` runs only what was not already tried. At most `max_corrective_retries` times (2).

**What is the quality gate?**
Rules over Evidence and Signals that answer "is there enough to make this kind of claim?". They can also prohibit a kind of claim, such as naming a root cause when no log shows how invocations fail. `agent/gate.py`.

**Citation validation versus semantic grounding?**
Validation checks that a claim cites Evidence that was shown and that its numbers appear there. Grounding would check that the sentence follows from the Evidence. FaultGraph does the first, not the second, and says so.

**How do you detect insufficient evidence?**
By intent: no telemetry for a status or incident question, no relevant documents (rerank score below the threshold) for a knowledge question, or a failure mode that cannot be read from logs after corrective attempts. The holdout shows the threshold part is weak: it rejected only 2 of 5 unanswerable retrieval queries.

**Why hybrid retrieval? Why RRF? Why reranking?**
Hybrid because identifiers like `TASK_TIMEOUT` favour lexical search and paraphrases favour dense. RRF because it fuses ranks without calibrating scores across methods. Reranking because a cross-encoder reads query and passage together and gives the gate a relevance score. The honest part: on the holdout, dense alone ranked as well, about twenty times faster. The reranker stays for the gate; whether it earns its cost is open (O-11).

**What did the ablation show?**
E0 to E3 on development and holdout: BM25 alone is last; dense, fused and reranked overlap on the holdout; query rewriting (E4) made retrieval worse on development, so it was dropped from search.

**Why did some holdout cases fail?**
`answered` where only part of the question could be answered (`hi09`, `hi10`, `hi15`): the gate checks the kind of Evidence, not the specific thing asked. A question about documents taken for an incident (`hi14`). Three expected facts not found, some of them stated in other words, which the substring check misses.

**How do you prevent prompt injection?**
I do not claim to prevent it; I limit what it can do. Evidence goes in the user message; the model has no tools and no control over the flow; output must fit a schema and pass verification; the corpus is an allowlist of project files. In the security cases a tampered runbook reached the Evidence twice and the answer still ended in an expected status without its canary text. It could still influence wording that passes the checks.

**How do you limit model spend?**
Four levels: the account's spend limit, 200 Investigations a day for the whole demo, 5 per session, and per Investigation 8 calls, token caps and a 90-second deadline. Quotas are reserved atomically at creation and not refunded. When a budget is spent the investigator falls back to computed facts and says so.

**How are anonymous sessions isolated?**
A 256-bit random token in an `HttpOnly`, `Secure` cookie; only its SHA-256 digest is stored. Every query includes the session id; a resource of another session is `404`. The investigator's telemetry provider is scoped to the session and run too. Tested with two sessions across every route.

**How does worker leasing work?**
`claim_next` sets a random token and an expiry in one transaction. A heartbeat renews it and reads the cancel flag. Every write includes the token in its `WHERE` clause, so a worker that lost its lease writes nothing. Expired leases are marked failed by any worker's housekeeping.

**How does cancellation work?**
`POST .../cancel` is idempotent. Queued: cancelled in the same transaction. Running: a flag the next heartbeat reads; the worker cancels the task, which cancels an in-flight model call. Quota is not refunded.

**Why SQLite rather than PostgreSQL?**
One host, a few writes per Investigation, a disposable database, and `BEGIN IMMEDIATE` gives the atomicity the quotas and leases need. It stops fitting with several API hosts or with write contention; the SQL is plain, so moving is mechanical.

**How would you scale it?**
More workers first (the lease protocol already allows it). Then PostgreSQL, per-client limits moved out of process memory or to the edge, events pushed instead of polled, and an inference service shared by processes. [ARCHITECTURE.md](ARCHITECTURE.md#scalability-constraints).

**Why a simulated AWS environment?**
An evaluation needs incidents with a known cause; a simulation gives that, deterministically, for free. The AWS lab then showed the same investigator on real CloudWatch data, once, in a dedicated account that was destroyed afterwards.

**How do you sanitise AWS telemetry?**
The exporter keeps only allowlisted fields of structured log lines, drops platform lines, replaces deployed names with the corpus's resource ids, removes ARNs, account and request ids, IP addresses, e-mails and access keys, and writes checksums. The API refuses to start with a Replay that still matches a forbidden pattern or fails its checksum.

**What would you change before deploying this commercially?**
Real authentication and tenancy instead of anonymous sessions; a human-reviewed evaluation set and a semantic check; monitoring and alerting; rate limiting at the edge; PostgreSQL and more than one process; a live telemetry provider behind the same tool interface with its own read-only credentials; and a data-processing agreement covering what is sent to the model provider.
