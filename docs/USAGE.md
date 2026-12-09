# Using FaultGraph

The interface, the command line and the HTTP API, with examples. For how it works inside, see [ARCHITECTURE.md](ARCHITECTURE.md) and [ORCHESTRATION.md](ORCHESTRATION.md).

## Interface

Open http://127.0.0.1:3000 after `make dev` or `make up`.

- **Overview**: the order backend as a diagram, every metric on one time axis, and the event feed. The state of each resource is computed from its last three samples. The part of the run the clock has not reached, and telemetry a run withholds, is hatched instead of drawn as zero.
- **Scenario Lab**: the four Presets and a builder for a custom incident, with the limits the API declares.
- **Investigator**: a panel that stays open across pages. It shows each step as it is decided, then the answer with numbered Citations. A Citation opens the Evidence as it was given to the investigator.
- **Retrieval Lab**: one query, with the BM25, dense, fused and final rankings side by side and the time each stage took.
- **Agent Traces**: the decisions, tool calls and Quality Gate checks of each Investigation.
- **Evaluations**: the stored results of every evaluation run, with the dataset, models, index and commit each was measured on, and the cases that failed.
- **Knowledge Base**: the indexed Sources and their Chunks.

The clock controls (pause, speed, skip, reset) sit in the header of every page. The interface follows the system's light or dark setting and works on a phone.

Not built yet: Incidents, FinOps and Settings pages, follow-up questions within a conversation, and interface actions requested by the agent. In Docker the worker has no models, so answers there are assembled from computed facts and say so.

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

`make eval` runs the ablation on the development set (E0 to E3, and E4 with `--rewrite`). See [Evaluation](EVALUATION.md) for what was measured.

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

## Replays and the AWS lab

A Replay is a frozen recording of telemetry. A Scenario Run can reproduce one under the same clock as a simulation (`{"replay_id": "..."}` instead of `preset_id`); its Evidence is labelled as replayed, its metrics keep the period they were recorded at, and it has no Answer Key. Replays live in `data/replays`, and each carries a manifest with where and when it was captured, what was done, what was removed, and a checksum. A Replay that fails its checksum or still holds an account id, an ARN, a request id or an address is refused when the API starts.

The recording is meant to come from [the AWS lab](../infra/README.md): two Lambda functions, two queues, a table and a bucket, described in Terraform, deployed once to a dedicated account, exercised with a few dozen synthetic orders and destroyed. FaultGraph has no live connection to AWS; the investigator only ever sees the exported Replay ([ADR 0016](adr/0016-aws-through-replays-only.md)).

```bash
make terraform-check   # format and validate; no credentials, no AWS call
make aws-plan          # needs credentials of the lab account; creates nothing
```

The lab was applied once, on 2026-12-04. `data/replays/lab-worker-timeout` is 21 minutes of its telemetry: 28 orders completed by a healthy worker, then a deployment that makes every invocation exceed its timeout, 72 timed-out invocations and 24 orders in the dead-letter queue. [What the session showed](../infra/README.md#what-the-first-session-showed) includes what went wrong on the way.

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

- **A model writes two objects**: the rewrite of the question (its intent) and the draft of the answer. Everything else is code. See [ADR 0015](adr/0015-rules-decide-models-write.md).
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
- Limits per day: 5 Investigations per session and 20 in total by default (200 in the public demo), 10 queued at a time, 2 running at a time (1 in the demo). Every limit of the demo is listed in [deploy/README.md](../deploy/README.md#limits).

## Evaluation commands

```bash
make eval            # retrieval ablation on the development set
make eval-agent      # investigator cases on the development set (EVAL_LLM=ollama by default; anthropic is paid)
make eval-security   # prompt-injection and disclosure cases
make eval-holdout    # both holdout sets; never tune anything on these results
```

What these measure and what the published runs showed: [EVALUATION.md](EVALUATION.md).
