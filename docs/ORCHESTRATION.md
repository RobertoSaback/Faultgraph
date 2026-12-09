# Orchestration

How one Investigation runs: as a job (queue, lease, events, cancellation) and as a graph (the steps of the investigator). Everything here is taken from `src/faultgraph/application/investigation_jobs.py`, `src/faultgraph/storage/investigation_store.py` and `src/faultgraph/agent/investigator.py`. The rule behind it is [ADR 0015](adr/0015-rules-decide-models-write.md): **rules decide, models write**.

## Agents, tools, workflows and orchestration

The words are used precisely here, because they are often blurred:

| | In FaultGraph | Decides |
|---|---|---|
| **Model** | A language model called twice per Investigation at most (plus one repair of each): to classify the question (rewrite) and to write a draft from Evidence already collected | Wording, and the intent label it proposes |
| **Tool** | One of five read-only functions over telemetry (`list_resources`, `get_metrics`, `get_recent_logs`, `get_queue_status`, `get_deployments`), plus document search | Nothing: typed inputs, structured results |
| **Workflow** | The LangGraph graph below: fixed stages, explicit transitions, a verification step, failure handling | Routing, by code reading the state |
| **Orchestrator** | The job system around it: queue, lease, heartbeat, budgets, deadline, cancellation, events | Lifecycle and limits |

There is one agent-shaped component, and it is not autonomous: the model never chooses a tool, a query, a next step or when to stop. That is a deliberate choice for an investigation whose output must be checkable ([ADR 0006](adr/0006-modular-monolith-single-agent-graph.md)). A model-directed loop would explore questions the planner does not anticipate, at the price of answers that are harder to bound, reproduce and evaluate; the evaluation shows where the fixed planner falls short (O-12, O-13 in [DECISIONS.md](DECISIONS.md)).

## The job

```mermaid
stateDiagram-v2
  [*] --> queued: POST /investigations<br/>(quota reserved in the same transaction)
  queued --> running: worker claims it under a lease
  queued --> cancelled: cancel
  running --> cancelled: cancel noticed at a heartbeat
  running --> failed: lease expires (worker gone)<br/>or unexpected error
  running --> answered
  running --> partial
  running --> insufficient_evidence
  running --> needs_clarification
  answered --> [*]
  partial --> [*]
  insufficient_evidence --> [*]
  needs_clarification --> [*]
  failed --> [*]
  cancelled --> [*]
```

- **Creation** (`investigation_store.create`): one `BEGIN IMMEDIATE` transaction checks the idempotency key, the session's and the deployment's daily quota and the number of Investigations waiting, freezes what may be observed (the Scenario Run up to its clock at that moment), inserts the row and its first event and reserves the quota. Over the daily quota: `429`. Too many waiting: `503`.
- **Claim** (`claim_next`): the oldest queued Investigation, if fewer than `max_concurrent_investigations` are running, with a fresh random lease token and an expiry.
- **Heartbeat**: renews the lease every `lease_seconds / 5` and reads the cancellation flag. If the renewal finds the token changed, the worker stops.
- **Events**: each graph step appends an event (the decision, never the prompt or model output) inside a transaction that also checks the token. Clients read them as server-sent events or by polling, from the table.
- **Finish**: the terminal write is conditional on the token. A worker that lost its lease cannot overwrite an outcome.
- **Lease expiry** (`reap_expired`, run by every worker's housekeeping): a running Investigation whose lease ran out is marked `failed` with `retryable: true`. It is not retried automatically; quota is not refunded.
- **Cancellation**: idempotent. A queued Investigation becomes `cancelled` at once. A running one is cancelled when the next heartbeat sees the flag, which cancels the task, including a model call in flight.
- **Resetting a Scenario Run** cancels its Investigations still in progress and keeps finished ones.

There is no automatic retry of a failed Investigation, by design: a retry could spend model calls twice, and the visitor can ask again within their quota.

## The graph

```mermaid
flowchart TD
  START((Start)) --> authorize
  authorize{{authorize<br/>deterministic}} -->|telemetry provider present| rewrite
  authorize -->|run given but no provider| abstain
  rewrite[rewrite<br/>LLM, or keyword fallback] --> plan
  plan{{plan<br/>deterministic}} -->|scope missing| clarification
  plan -->|unsupported or cost question| abstain
  plan -->|otherwise| collect
  collect[collect<br/>tools + document search] --> assemble
  assemble[assemble<br/>deterministic: Evidence, Signals, pack] --> gate
  gate{{gate<br/>deterministic}} -->|recoverable and budget left| repair
  gate -->|insufficient| abstain
  gate -->|sufficient or partial| generate
  repair[repair<br/>deterministic: next tools and queries] --> collect
  generate[generate<br/>LLM, or nothing] --> verify
  verify{{verify<br/>deterministic}} -->|claims survive, or documents to show| finalize
  verify -->|nothing to state, no documents| abstain
  clarification[clarification<br/>terminal status] --> finalize
  abstain[abstain<br/>terminal status] --> finalize
  finalize[finalize<br/>assembles the answer] --> DONE((Done))
```

| Node | Kind | Reads | Writes | Routes to |
|---|---|---|---|---|
| `authorize` | Validation | request, deps | `limitations` | `rewrite`; `abstain` if a Scenario Run is given but no telemetry provider is configured |
| `rewrite` | LLM-backed, with a deterministic fallback | question, catalogue | `rewrite` (intent, entities, queries) | `plan` |
| `plan` | Deterministic routing | rewrite, whether a run is in scope | `plan`, pending tools and queries | `clarification` if the scope is missing; `abstain` if unsupported (including cost questions); else `collect` |
| `collect` | Tool execution | pending tools and queries, meter | tool results, documents, warnings | `assemble` |
| `assemble` | Deterministic | tool results, documents | Evidence, Signals, the pack shown to the model | `gate` |
| `gate` | Validation and routing | intent, Evidence, Signals, budgets | `gate` decision, missing evidence, prohibited claims | `repair` if recoverable and attempts left; `abstain` if insufficient; else `generate` |
| `repair` | Deterministic | gate decision | next tools and document queries, `attempt + 1` | `collect` |
| `generate` | LLM-backed | question, scope, pack, Signals, gate decision | `draft` or none | `verify` |
| `verify` | Validation and routing | draft, Evidence, Signals | claims, removed claims, status, `generation` | `finalize`; `abstain` if nothing can be stated and no document can be shown |
| `clarification` | Terminal status | | `needs_clarification` | `finalize` |
| `abstain` | Terminal status | | `insufficient_evidence` | `finalize` |
| `finalize` | Deterministic | everything | the `FinalAnswer` | end |

### State

The state is a `TypedDict` (`State` in `investigator.py`). Its groups:

- **Input**: `request` (question, `as_of`, and an `ObservationContext` naming the session, the Scenario Run and the frozen clock), `on_step`.
- **Budget**: `meter` (model calls, tool calls, searches, tokens, start time), `attempt`.
- **Plan**: `rewrite`, `plan`, `pending_tools`, `pending_doc_queries`, and what was already tried: `attempted` (tool fingerprints) and `tried_doc_queries`. The same call on the same snapshot would return the same result, so nothing is called twice.
- **Evidence**: `tool_results`, `documents`, `warnings`, `evidence`, `signals`, `pack`.
- **Decision**: `gate`, `draft`, `claims`, `removed`, `summary`, `generation` (`llm`, `deterministic` or `none`), `status`, `clarification`, `limitations`.
- **Output**: `trace` (one step per node, with timing and a decision summary) and `answer`.

Inputs and outputs are Pydantic models in `agent/schemas.py` (`InvestigationRequest`, `RewritePlan`, `AnswerDraft`, `GateDecision`, `FinalAnswer`) and `domain/models.py` (`Evidence`, `Claim`, `ToolResult`).

### What the model receives and returns

- **Rewrite**: the question and the resource catalogue; returns a `RewritePlan` that is then normalised: entities outside the catalogue are dropped. If the call is refused, fails or returns an invalid object twice, `fallback_rewrite` classifies by keywords.
- **Generate**: the question, the scope (which data, observed up to when), the pack of Evidence with short aliases (`E1`, `E2`, …), the computed Signals and the gate's decision including what it prohibits claiming. Evidence is in the user message, never the system message. Returns an `AnswerDraft` of typed claims citing aliases.

Both calls use structured output validated against the schema. An output that does not validate gets one repair message; a second failure means no output from that step.

### The Quality Gate

The gate asks "is there enough Evidence for the kind of answer asked for?", not "was retrieval good?". Examples of its rules (`agent/gate.py`):

- A knowledge question needs relevant documents: rerank score at or above the threshold, or `partial` if no reranker can judge relevance.
- A status or incident question needs telemetry observations; none is `insufficient`.
- In an incident, errors with no log record that shows how invocations fail make the failure mode unknown. If there is budget, that is `recoverable`: fetch the next tools in a fixed order. Otherwise the answer is `partial` and **naming a root cause is prohibited**.
- Observed error codes trigger a corrective document search for that symptom (for example `TASK_TIMEOUT`) if it was not searched yet.
- A growing backlog with no errors prohibits blaming a capacity setting.

### Verification

`agent/verify.py` checks the draft:

- A Finding or Hypothesis citing no Evidence that was shown is removed.
- A number absent from the cited Evidence, its rendering, and the Signals resting on it, removes the claim.
- A Finding resting only on documents becomes a Hypothesis, except for knowledge questions: a runbook says how things work, not what happened.
- Causal wording becomes a Hypothesis when the gate prohibited naming a cause.
- The model's summary is kept only if no claim was changed and it states no unsupported number; otherwise the summary is rebuilt from the surviving claims.
- If no supported claim survives, the computed Signals become the answer (`generation: deterministic`). If there are none either, the answer is `insufficient_evidence`, or a `partial` answer that attaches the most relevant passages.

**This is not semantic verification.** A claim can cite real Evidence, repeat its numbers and still draw a conclusion the Evidence does not support. The checks remove some classes of unsupported output; they do not establish entailment. A proposed extension, and how it would have to be evaluated, is in [EVALUATION.md](EVALUATION.md#semantic-verification-a-proposal).

## Budgets

```mermaid
flowchart TB
  p[Provider account<br/>spend limit set by the operator] --> g
  g[Deployment, per UTC day<br/>200 Investigations in the demo] --> s
  s[Session, per UTC day<br/>5 Investigations] --> i
  i[Investigation<br/>8 model calls, 6 tool calls,<br/>2 corrective attempts, 90 s] --> c
  c[Model call<br/>context and output token caps,<br/>timeout bounded by the deadline left]
```

- Quotas above the Investigation are reserved when it is created and never refunded, including on cancellation or failure.
- Inside an Investigation, the `_Meter` reserves before each call: a model or tool call is refused once its budget or the deadline is spent. The refusal is recorded in the trace (`budget_exhausted`).
- A model call's timeout is the smaller of the configured timeout and the time left before the deadline.
- Tokens reported by the provider are recorded per Investigation (`usage`) and added to the day's counter. Money is not computed anywhere: no price is applied to tokens, at run time or in evaluations. Spend is bounded by call budgets and quotas, and capped by the provider account's own limit.

When the model is unavailable, refuses, fails twice or its budget is spent, the investigator does not stop: the rewrite falls back to keyword rules, and the answer is built from computed Signals. The answer says so (`generation: deterministic`, no `model_id`), and the interface shows "No language model was used".

## Failure handling

| Failure | Result |
|---|---|
| Telemetry source withheld by the scenario | The tool returns an error status with what is missing; the gate lists it as missing evidence |
| Tool call outside the catalogue or the scope | Denied by the tool layer; recorded as such |
| Dense model or reranker missing or failing | Search degrades and says so; the answer lists it as a limitation |
| Model output invalid | One repair, then fallback |
| Model unavailable or timed out | Fallback, no draft |
| Deadline spent | Remaining calls refused; the answer lists "the time budget of the investigation ran out" |
| Unexpected exception in the graph | `failed`, with the exception type only; no partial draft is shown |
| Worker dies | Lease expires; `failed`, retryable by the visitor |

Tests for these paths: `tests/integration/test_investigator.py` (budgets, invalid output, spent deadline, corrective-loop bounds, unexpected error, missing logs, cross-session context) and `tests/integration/test_investigation_jobs.py` (cancellation, lease loss, queue limits, idempotency, retention).

## Observability

Per Investigation, stored and served to its session:

- Status, timestamps (created, started, finished), the frozen observation point and the index version.
- The trace: each node, its duration and a decision summary (tool calls with status and error code, gate checks and reason codes, which queries ran, how many claims were kept or removed, whether a fallback was used).
- `usage`: model calls, tool calls, searches, corrective attempts, input and output tokens as reported by the provider, elapsed time.
- Events, in order, with sequence numbers.

Not stored: prompts, model output before verification, or any reasoning. Requests carry an `X-Request-ID`. There are no metrics endpoints and no external monitoring in the demo ([deploy/README.md](../deploy/README.md#not-done)).

## Known limitations

- The planner is fixed. Questions it does not anticipate are classified into the nearest intent; two holdout cases asked about documents and were told to start a Scenario Run.
- The gate checks that Evidence of the right kind exists, not that the specific thing asked can be read from it, so some answers are `answered` where `partial` was right.
- Verification is lexical, as described above.
- Concurrency is one Investigation at a time in the demo.
