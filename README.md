# FaultGraph

> Simulate failures. Investigate systems. Validate evidence.

FaultGraph observes a fictional order-processing backend, investigates its failures with an evidence-bound agent, and measures the quality of its own retrieval.

**Status:** milestones M0 to M9 are done. The demo is public at <https://faultgraph.robertosaback.dev>, with Claude Haiku 5.5 writing the answers from the Evidence that code collects. The whole flow works in a browser on simulated data and on a Replay of a real incident recorded in AWS. Retrieval and the investigator are measured on a holdout set written independently of the system; [the results](evals/results/README.md) include what failed.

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

Nothing here calls AWS or any paid service. The only code that does is the operator tooling under `make aws-*`, which is never run by these commands. The first run downloads two small open models from Hugging Face. The image built by `make up` carries no models, so search inside it is lexical-only and says so; the demo stack below carries them.

```bash
make demo-up    # the public-demo stack with HTTPS at https://localhost:8443
make demo-down
```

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

`make eval` runs the ablation on the development set (E0 to E3, and E4 with `--rewrite`). See [Evaluation](#evaluation) for what was measured.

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

The recording is meant to come from [the AWS lab](infra/README.md): two Lambda functions, two queues, a table and a bucket, described in Terraform, deployed once to a dedicated account, exercised with a few dozen synthetic orders and destroyed. FaultGraph has no live connection to AWS; the investigator only ever sees the exported Replay ([ADR 0016](docs/adr/0016-aws-through-replays-only.md)).

```bash
make terraform-check   # format and validate; no credentials, no AWS call
make aws-plan          # needs credentials of the lab account; creates nothing
```

The lab was applied once, on 2026-12-04. `data/replays/lab-worker-timeout` is 21 minutes of its telemetry: 28 orders completed by a healthy worker, then a deployment that makes every invocation exceed its timeout, 72 timed-out invocations and 24 orders in the dead-letter queue. [What the session showed](infra/README.md#what-the-first-session-showed) includes what went wrong on the way.

## Public demo

`deploy/compose.demo.yml` is the stack meant for a public host: a Caddy proxy with HTTPS in front of the frontend, the API and one worker, in the `public-demo` Profile. That Profile refuses to start with AWS telemetry enabled or with an origin that is not `https`. The image carries the models and the dense index, so retrieval there is the one that was evaluated.

Measured on a development machine on 2026-12-04, without a language model: about 1.1 GB of memory for the whole stack, 0.5 s for a hybrid search with reranking, 3.9 s when eight arrive at once, and 1.6 s for an Investigation of the recorded AWS incident. On the public host (2 vCPU, 8 GB) on 2026-12-05 the same search takes 0.6 s, the stack uses about 1 GB, and the browser tests pass against the public address. [The runbook](deploy/README.md) has both sets of measurements, the limits and what is not done.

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

## Evaluation

```bash
make eval            # retrieval ablation on the development set
make eval-agent      # investigator cases on the development set, with the local model
make eval-security   # prompt-injection and disclosure cases
make eval-holdout    # both holdout sets; not for tuning
```

There are two kinds of dataset, each with a development set and a holdout set, plus a small security set. The holdout sets were written by a separate model session that saw the corpus and the simulator but not the retrieval code, the investigator or the development sets. Configurations and thresholds are chosen on the development sets and frozen before the holdout is run. All questions and judgments were written by language models and **none was reviewed by a person**. Details are in [evals/datasets](evals/datasets/README.md).

Results of the runs of 2026-12-04, from [evals/results](evals/results/README.md):

| | Development | Holdout |
|---|---|---|
| Retrieval, nDCG@10 of the configuration in use (E3) | 0.810 | 0.694 (0.621 to 0.762) |
| Retrieval, nDCG@10 of dense search alone | 0.790 | 0.710 |
| Answerable queries the relevance threshold accepts | 38 of 39 | 24 of 27 |
| Unanswerable queries it rejects | 4 of 5 | 2 of 5 |
| Investigator cases that ended in an expected status | 17 of 18 | 11 of 16 |
| Investigator cases that stated something unsupported | 0 | 0 |

What they say:

- The holdout does not show that hybrid search with reranking ranks better than dense search alone, which is twenty times faster. The reranker is kept because the Quality Gate uses its scores, and the question stays open.
- A threshold on the reranker's score does not separate unanswerable questions from answerable ones on the holdout.
- With Claude Haiku 5.5, the checker flagged one holdout answer (`hi05`) for naming error codes that the case says nothing visible supports; it was not read by hand. Apart from that the investigator invented no failure and cited no missing Evidence in any case, including the one where a tampered runbook reached its Evidence. Its failures are of two kinds: it asked for a Scenario Run when the question could be answered from the documents, and it reported `answered` where the Evidence supports only part of what was asked.
- Verification checks Citations and numbers. Nothing measures whether a sentence is a fair reading of its Evidence.
- An answer written by a local `qwen3:4b` on a CPU took about two minutes; with Claude Haiku 5.5 through the API it takes about six seconds.

## Layout

| Path | Contents |
|---|---|
| `src/faultgraph/domain` | Models, enums, settings. No I/O. |
| `src/faultgraph/ingestion` | Allowlisted sources, Markdown parsing, chunking and index bundles. |
| `src/faultgraph/retrieval` | Tokenizer, BM25, dense search, RRF and the hybrid searcher. |
| `src/faultgraph/evaluation` | Metrics, the retrieval ablation runner, the investigator runner and pooling of judgments. |
| `src/faultgraph/scenarios` | Discrete-event engine, virtual clock, Presets and topology. Pure: no I/O besides reading preset files. |
| `src/faultgraph/agent` | The investigator: graph, planner, tools, Signals, Quality Gate and verification. |
| `src/faultgraph/application` | Use cases: sessions, Scenario Runs, Investigations as jobs and the worker. |
| `src/faultgraph/providers` | Telemetry and LLM interfaces, the stored telemetry provider (simulations and Replays), and the Ollama and stub models. |
| `src/faultgraph/lab` | Operator tools for the AWS lab: account check, synthetic orders, the Replay exporter and its sanitiser. |
| `src/faultgraph/storage` | SQLite connection, SQL migrations, and the Scenario Run and Investigation stores. |
| `src/faultgraph/api` | FastAPI application. |
| `apps/web` | Next.js frontend: pages in `app`, shared state and components in `components`, API client and generated types in `lib`, browser tests in `e2e`. |
| `data` | The corpus ([source allowlist](data/sources.yaml), runbooks, reference documents) and the Preset catalogue. |
| `infra` | The AWS lab: Terraform, the code of its two Lambda functions and [how to run it](infra/README.md). |
| `deploy` | Dockerfiles, the demo's Compose file and Caddyfile, and [the demo runbook](deploy/README.md). |
| `evals/datasets` | Development, holdout and security sets: retrieval queries with relevance judgments, and investigator cases. |
| `evals/fixtures` | Documents indexed only for a test case, such as a runbook that carries a prompt injection. |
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
| M6 | Interface | Done |
| M7 | Evaluation | Done |
| M8 | Real AWS | Done |
| M9 | Public demo | Done |

## License

MIT
