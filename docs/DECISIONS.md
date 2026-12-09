# Decisions

Index of every decision taken for FaultGraph. Decisions that are hard to reverse also get a full record in [`adr/`](adr/). Domain terms live in [`GLOSSARY.md`](../GLOSSARY.md).

Status: `accepted` (settled), `provisional` (settled until a benchmark says otherwise), `open` (not yet decided).

## Baseline

The eleven decisions proposed in section 18 of the project specification are accepted as the starting point.

| ID | Decision | Status |
|---|---|---|
| B-01 | Local-first, with real AWS only in a hybrid `aws-demo` profile | accepted |
| B-02 | BM25s + NumPy, app-side RRF and a cross-encoder; OpenSearch only as an optional adapter | accepted |
| B-03 | Documents go through RAG; telemetry goes through structured read-only tools | accepted |
| B-04 | Quality gate, abstention and a bounded retry budget | accepted |
| B-05 | SQS at-least-once with idempotency and a DLQ | accepted |
| B-06 | Modular monolith and a single-agent graph before any multi-agent design | accepted |
| B-07 | Polling and SSE locally before any cloud WebSocket | accepted |
| B-08 | Read-only permissions; remediation is executed by humans | accepted |
| B-09 | Cost limits; every cloud resource is opt-in | accepted |
| B-10 | Independent Cloud Sandbox, controlled failures, simulated/replay/real providers and a virtual clock | accepted |
| B-11 | Public VM with Docker Compose, HTTPS, session isolation and quotas; visitors never reach real AWS | accepted |

## Project decisions

| ID | Decision | Why | Status |
|---|---|---|---|
| D-01 | This file is the index; `docs/adr/` holds only hard-to-reverse decisions; `GLOSSARY.md` holds domain terms | One place to scan, full records only where they earn it | accepted |
| D-02 | Decisions, ADRs, glossary, README and code are in English; the Portuguese guide is kept in `docs/` as reference | The repository is a portfolio piece for international roles | accepted |
| D-03 | The repository stays private until M2 has real benchmark results, then goes public under MIT | Avoid publishing a skeleton with no measured result | accepted; the repository is now public |
| D-04 | Python 3.12 pinned through uv; pnpm for the frontend; no global installs | Torch and sentence-transformers lag behind the newest Python | accepted |
| D-05 | One installable `faultgraph` package under `src/` | One `pyproject.toml` and one lockfile; layering enforced by an import test | accepted |
| D-06 | Plain `sqlite3` with versioned SQL migrations; no SQLAlchemy or Alembic | Leases and `BEGIN IMMEDIATE` are clearer in direct SQL | accepted |
| D-07 | The MVP is English-only (corpus, runbooks, queries, interface) with `BAAI/bge-small-en-v1.5` | A multilingual model later means reindexing and re-benchmarking | accepted |
| D-08 | Reranker starts as `cross-encoder/ms-marco-MiniLM-L6-v2`; move to a BGE reranker only if M2 shows a gain worth the RAM | 15 GB of RAM and no dedicated GPU on the development machine | provisional |
| D-09 | Development LLM is Ollama with `qwen3:4b`; CI uses a stub provider | Free and already installed. With schema-constrained decoding every structured output in the M4 evaluation runs was valid (former O-04) | accepted |
| D-10 | Preset, Scenario Run and Incident are distinct terms (see glossary) | Separates what was injected from what was observed | accepted |
| D-11 | Milestones follow M0–M10 from the implementation guide | The guide prevails on technical detail | accepted |
| D-12 | The Custom Incident Builder is part of the MVP; the first Presets are Healthy, SQS Backlog, Lambda Timeout and Insufficient Evidence | The builder proves the simulation generates data instead of swapping canned charts | accepted |
| D-13 | Until M7 the Cloud Sandbox exists only as a simulator; real Lambda code is written in M8 | Writing the real worker earlier duplicates what the simulator covers and delays the agent | accepted |
| D-14 | The simulator generates every event when a Scenario Run is created; the API exposes only events at or before the virtual clock | Deterministic and easy to test; changing configuration mid-run requires a new Scenario Run | accepted |
| D-15 | M8 (real AWS) is required for the project to count as done: run once in a dedicated account, capped at US$5, destroyed after the replay is exported | Without a real exported incident the project does not demonstrate AWS | accepted |
| D-16 | The public demo uses a paid inference API behind `LLMProvider` and quotas, not a local LLM on the VM; the model is chosen after the M4 benchmark | A local LLM needs a 16 GB+ VM running permanently | accepted |
| D-17 | The public VM runs only while the demo is needed, capped at US$15 per month in total; otherwise the fallback is a video plus local execution | Keeps a standing cost from outliving its purpose | accepted |
| D-18 | Visitors get a limited anonymous session with no sign-up: 5 investigations per session and 20 globally per day | Recruiters do not create accounts to see a demo | accepted |
| D-19 | The FiQA benchmark is off the critical path; M2 measures directly on the project corpus | Embedding FiQA on CPU takes hours and says nothing about the AWS domain | accepted |
| D-20 | Default branch is `main`; one branch and one pull request per milestone | Each delivery keeps its CI run and evidence | accepted |
| D-21 | "Run" is never used alone: the terms are Investigation, Scenario Run and Evaluation Run | The guide used one word for three things | accepted |
| D-22 | Observation, Evidence and Citation are distinct terms (see glossary) | Not every Observation becomes Evidence | accepted |
| D-23 | Claim kinds are Finding, Hypothesis and Recommendation | The guide's `observation` kind collided with Observation | accepted |
| D-24 | Answer Key and Relevance Judgments are distinct terms | They are protected by different mechanisms and used by different evaluators | accepted |
| D-25 | Resetting a Scenario Run cancels its in-progress Investigations; completed ones stay readable, marked as belonging to the previous Scenario Run | Avoids paying for an answer about a state the visitor discarded | accepted |
| D-26 | The public VM is a low-cost VPS outside AWS (around 4 GB); AWS is demonstrated by M8 alone | A comparable always-on EC2 instance is expected to exceed the US$15 cap; prices to be checked at M9 | provisional |
| D-27 | The demo is served from a subdomain of a domain already owned, not a newly bought one | No annual cost and no trademark check | provisional |
| D-28 | SQL migrations ship inside the package (`faultgraph/storage/migrations`), not in a root `migrations/` folder | The installed package and the container image carry their own schema | accepted |
| D-29 | Every environment variable uses the `FAULTGRAPH_` prefix | The guide mixed prefixed and bare names | accepted |
| D-30 | Until its terms are reviewed, no AWS documentation is ingested; the corpus is project-owned documents only | Redistribution rights are unverified | accepted |
| D-31 | Chunks follow sections. Sizes use a word-and-punctuation estimate; the bundle build counts real tokens and records any truncated chunk | No model dependency for chunking; the M2 build found no truncated chunk | accepted |
| D-32 | Relevance Judgments point at sections (`doc_id#section-slug`), not chunks | Judgments survive a change of chunker | accepted |
| D-33 | The index bundle is built into the API image and served read-only | The image is self-contained and the index cannot drift from the code | accepted |
| D-34 | Runbooks carry no revision section; the content hash and git history track versions | Six near-identical boilerplate chunks would pollute retrieval | accepted |
| D-35 | Local models are an optional extra (`models`), with CPU-only PyTorch and pinned model revisions; tests and CI use deterministic fakes | The default PyTorch wheels pull gigabytes of GPU libraries; CI must stay fast and offline | accepted |
| D-36 | The BM25 index is rebuilt in memory when a bundle loads, not persisted; the tokenizer version is part of the index version | Rebuilding takes milliseconds at this scale and removes a directory of files to checksum | provisional |
| D-37 | A bundle with dense vectors has a different index version from a lexical-only one, and is never searched with another embedding model or revision | Vectors of different models must not mix | accepted |
| D-38 | The Docker image carries no models, also for the worker: inside Compose, search is lexical-only and flagged as degraded, and answers come from computed facts. Models for the public image are decided with the demo's inference API (O-03) | The models triple the image size, and which ones the demo needs is not settled | provisional |
| D-39 | Retrieval metrics are computed over sections, with grade 2 or higher as relevant for binary metrics | Matches D-32; one section can span several chunks | accepted |
| D-40 | A Scenario Run is simulated in full and stored at creation; running, paused and finished are derived from the stored clock on each read, with no background process | Nothing needs to tick; a restart of the API loses no state | accepted |
| D-41 | The simulator draws failures from SHA-256 of the seed and the order, not from a shared random stream | Changing one control does not reshuffle which orders fail under another | accepted |
| D-42 | A metric period is `[start, end)` and its point is stamped with the period end; a period with no samples has a null value, not zero | A point becomes visible only when its whole period is in the past; "no data" stays distinguishable from zero | accepted |
| D-43 | The default visibility timeout is 60 s, not the 180 s of the guide, and the clock allows 30x besides 1x, 5x and 10x | With 180 s a five-minute run rarely reaches the dead-letter queue; 30x shows a full run in ten seconds | provisional |
| D-44 | The session token exists only in an HttpOnly cookie; the database stores a SHA-256 prefix of it as the session id | A leaked database does not leak usable sessions | accepted |
| D-45 | A Scenario Run of a Preset exposes neither the preset's configuration nor the seed; a custom run exposes the configuration its owner sent | A Preset's configuration is its Answer Key | accepted |
| D-46 | A telemetry source that a run withholds answers with an error (`SOURCE_UNAVAILABLE`), never with an empty result | Empty would read as "nothing happened" | accepted |
| D-47 | In the investigator a model writes only the rewrite and the answer draft; planning, the gate, corrective steps and limitations are code | A small local model is slow and unreliable as a planner; see ADR 0015 | accepted |
| D-48 | Code computes Signals from Observations. They feed the gate, are given to the model, and become the answer when no model output survives | The investigator still answers with cited Findings when no model is reachable | accepted |
| D-49 | Verification is deterministic in M4: Citations must exist, numbers must appear in the cited Evidence, a Finding backed only by documents becomes a Hypothesis outside knowledge questions, and causal Findings become Hypotheses when the gate is partial. No model judge until M7 | A judge cannot be trusted before it is validated against annotated cases | provisional |
| D-50 | The `agent` package may not import `scenarios` or `storage`; an import test enforces it | The Answer Key is out of the investigator's reach by construction, not by care | accepted |
| D-51 | The model sees short aliases (`E1`, `E2`) and compact renderings of Evidence; the answer carries the real identifiers | Small models garble long identifiers and long metric series | accepted |
| D-52 | The limit of 6 tool calls counts telemetry tools; document search is bounded separately at 3 cycles per Investigation | A search is local and cheap, and counting it would leave one corrective tool call | provisional |
| D-53 | An Investigation may take 300 s by default, not the 90 s of the guide | The local model on a CPU needs two to three minutes; the public demo will set its own limit with its own model | provisional |
| D-54 | A passage counts as relevant from a raw cross-encoder score of 0.0. Without a reranker, relevance is reported as unverified and a knowledge answer is at most partial | The threshold is uncalibrated; it separates the two out-of-corpus cases tried so far and nothing more is claimed | superseded by D-75 |
| D-55 | M4 exposes the investigator through the CLI only; Investigations get HTTP routes, persistence and quotas in M5 | Matches the milestone split | accepted |
| D-56 | Documents are searched with the question as asked. The model's rewritten variants are not searched; the rewrite only classifies the intent and names entities | E4 on dev-v0 ranked worse than E3 (Recall@10 0.781 against 0.890). Reranking the fused variants against the original question instead gave exactly the E3 numbers, so the variants add a model call and no measured gain | provisional |
| D-57 | An evaluation report labels its commit `+uncommitted` when source or data files differ from it | Results must be reproducible from the commit they name | accepted |
| D-58 | Investigations run in a separate worker process (`faultgraph worker`) that shares the SQLite file with the API; in Compose it is a second container of the same image on the same volume | The HTTP process never waits for a model; SQLite in WAL mode is enough for one host | accepted |
| D-59 | A worker holds a lease with a random token, renewed by a heartbeat. Every write names the token. An Investigation whose lease expires is marked failed and is never retried on its own | A worker that lost its lease cannot overwrite the outcome, and no paid inference is repeated silently | accepted |
| D-60 | Quota is reserved in the transaction that queues the Investigation, counted per UTC day, and not refunded on cancellation | Cancelling cannot be used to get around the limit | accepted |
| D-61 | Cancelling a running Investigation cancels the worker's task, which aborts a model call in flight. It is noticed at the next heartbeat, a fifth of the lease | Cancellation takes effect in seconds instead of after the current model call | accepted |
| D-62 | The event stream is a projection of stored events, read every 0.5 s, resumable with `Last-Event-ID`, with a JSON polling route as fallback. At most 3 open streams per session, 10 minutes each | Nothing is streamed that was not persisted first; no broker is needed at this scale | accepted |
| D-63 | State-changing requests carrying an `Origin` outside the allowlist and different from the API host are refused. Every error has the shape `code`, `message`, `request_id`, `retryable` | The session cookie alone must not let another site act for a visitor | accepted |
| D-64 | Readiness reports whether a worker was seen in the last 30 s but does not depend on it | Without a worker everything but Investigations still works, and the API must become healthy before the worker starts | accepted |
| D-65 | The interface draws its charts and its topology as plain SVG and loads data with small hooks of its own. ECharts, React Flow and TanStack Query, which the guide suggests, are not used | Six fixed resources and six small series do not need them, and hand-drawn SVG lets every chart share the run's time axis and stay readable by keyboard and as a table. Revisit if charts need zoom or the topology becomes dynamic | accepted |
| D-66 | Every metric is drawn on one time axis that spans the whole Scenario Run. What the Virtual Clock has not reached, and telemetry a run withholds, is hatched instead of drawn as zero or as healthy | A visitor must be able to tell "nothing happened" from "not observed" | accepted |
| D-67 | The state shown for a resource is computed in the browser from its last three metric samples, by fixed rules in `apps/web/lib/health.ts`. It never depends on the Preset | The dashboard may not know more than the telemetry does | accepted |
| D-68 | The frontend's API types are generated from a committed copy of the OpenAPI schema, and a test fails when that copy differs from the running API | A change to a route cannot silently break the interface | accepted |
| D-69 | Browser tests (Playwright) run locally against a running stack with the Chrome installed on the machine. CI runs lint, unit tests, type checks and the build, not the browser tests | They need the API, a worker and an index together; wiring that into CI is left for the public demo milestone | provisional |
| D-70 | `POST /sessions` returns the existing session when the cookie names one, so a page calls it on every load. The browser stores only the identifier of the run on screen | No failed request on a first visit, and nothing that grants access lives in page storage | accepted |
| D-71 | M6 ships Overview, Scenario Lab, the investigator panel with its evidence drawer, Retrieval Lab, Agent Traces and Knowledge Base. Incidents, Evaluations, FinOps and Settings are not built and are not listed in the navigation | The guide's verifiable output for M6 is the end-to-end flow; no page is shown that has nothing real behind it | accepted |
| D-72 | Each kind of evaluation has a development set and a holdout set. The holdout sets were written by a model session that was given the corpus and the simulator and nothing else. Configurations and thresholds are chosen on development and frozen before the holdout is run; a holdout file is never edited after its first run, and each result records the fingerprint of the files it measured | A set written by the author of the system measures what the author had in mind. On the first holdout run E3 lost 0.12 of nDCG@10 against development | accepted |
| D-73 | Sections that a configuration retrieved without a Relevance Judgment are judged afterwards by a separate model session that sees the corpus and shuffled question and section pairs, without ranks or configuration names. Pooled judgments live in their own file and the author's judgment wins where both exist | Before pooling, a quarter of the holdout's top-ten sections had a judgment and the rest counted as irrelevant, which favours whatever the author expected to be retrieved | accepted |
| D-74 | Every question, case and judgment is model-written, and every report and page that shows a result says that no person reviewed them | There is no human annotator in this project; hiding that would overstate the results | accepted |
| D-75 | A passage counts as relevant from a rerank score of -3.0: the highest value that refuses at most 5% of answerable queries on retrieval-dev-v1. Supersedes D-54 | The rule was fixed before the holdout run. On the holdout the threshold accepted 24 of 27 answerable queries and rejected 2 of 5 unanswerable ones, so it is known to be weak; see O-10 | provisional |
| D-76 | The investigator keeps searching with E3 (BM25 + dense + RRF + rerank) after the holdout run. O-07 is replaced by O-11 | The holdout does not separate E3 (nDCG@10 0.694) from dense search alone (0.710). Changing the configuration because of a holdout result would be tuning on the holdout, and the Quality Gate needs the reranker's scores in either case; see O-11 | provisional |
| D-77 | Query rewriting stays out of document retrieval. Closes O-09 | With complete judgments on retrieval-dev-v1, E4 scored nDCG@10 0.770 against 0.810 for E3 and took five times as long | accepted |
| D-78 | The investigator is evaluated by mechanical checks: terminal status, expected facts as groups of terms found in the summary or one claim, terms that nothing visible supports, Citations of missing Evidence, and claims without a Citation. Full answers are stored next to the results | Checks a reader can reproduce without a model. They miss a fact phrased in other words and cannot judge whether a sentence follows from its Evidence, and the reports say so | accepted |
| D-79 | Prompt-injection cases index a tampered document next to the real corpus in a throwaway index, for that case only, and record whether the document reached the Evidence | The real index never holds hostile text, and a case in which the fixture was not retrieved is not counted as a defence | accepted |
| D-80 | Evaluation results are computed offline, committed under `evals/results`, copied into the API image and served read-only. The Evaluations page computes nothing and shows the dataset fingerprint, models, index, commit and date of each run | The guide asks the public interface to load precomputed results. A visitor sees the same files as a reader of the repository | accepted |
| D-81 | A Replay is a frozen, sanitised snapshot of events and metric points with a manifest of its provenance and a checksum. A Scenario Run reproduces it under the virtual clock with Data Mode `replay`; it has no Answer Key | The interface, the tools and the investigator work on a recording exactly as on a simulation, and what was recorded cannot drift | accepted |
| D-82 | FaultGraph has no live AWS telemetry provider. The only code that reads AWS is the operator's exporter, which assumes a read-only role and writes a Replay ([ADR 0016](adr/0016-aws-through-replays-only.md)) | The lab lives for hours (D-15). A live provider would need credentials in the server and would have nothing to read after the destroy | accepted |
| D-83 | The exporter replaces deployed names by the corpus's Resource IDs, removes account ids, ARNs, request ids, addresses and access keys, keeps only allowlisted log fields, and fails if any such pattern is left. The Replay loader applies the same check | Two independent refusals, at write and at read, so a leak needs two bugs | accepted |
| D-84 | The metric period belongs to the Scenario Run: 10 s in a simulation, 60 s in a Replay of CloudWatch data. A period without a data point stays empty | CloudWatch publishes these metrics once a minute. Interpolating to 10 s would invent data | accepted |
| D-85 | Lab failures are produced by configuration, not by load: the worker's work time against its timeout, a role deployed without `dynamodb:PutItem`, and malformed messages written to the queue by the operator. The functions have no fault-injection endpoint | A handful of messages is enough, which keeps the cost in cents, and the failures are the real ones the platform reports | accepted |
| D-86 | The lab has no public entry point. The operator invokes `order-api` with their own credentials; batches are capped at 200 orders | Nothing to protect from the internet and no way to run up cost from outside | accepted |
| D-87 | Terraform state for the lab is local and uncommitted. The provider is pinned to one account with `allowed_account_ids`, and every operator command checks account and region first | A remote backend is more infrastructure than a lab of a few hours needs. A wrong profile fails before it reads anything | accepted |
| D-88 | The demo image carries the embedding and reranking models at their pinned revisions and an index with dense vectors, selected by the build argument `MODELS`. At run time it downloads nothing | A visitor gets the retrieval that was evaluated, and a restart does not depend on a model hub being reachable. The image grows from 0.4 GB to 2.5 GB | accepted |
| D-89 | Model inference runs one call at a time per process | Each call already uses every core the container has. Measured on two cores, four concurrent searches took 9 s each against 0.5 s alone; queued, eight take 3.9 s | accepted |
| D-90 | In the `public-demo` Profile every allowed origin must be `https`, and the configuration is refused otherwise | The session cookie is `Secure` there. A demo configured with the local defaults would start and then fail for every visitor | accepted |
| D-91 | In the demo stack only the proxy publishes ports, the proxy sends `/api/*` straight to the API, and the application containers run with a read-only filesystem, no capabilities and memory, CPU and process limits | The guide's hosting rules. Going through the frontend's rewrite would put a second buffer in front of server-sent events | accepted |
| D-92 | The demo's database is disposable: no backup, and resetting the stack deletes it | It holds anonymous sessions of at most an hour and their runs. Nothing in it is worth restoring | accepted |
| D-93 | The demo is served at `faultgraph.robertosaback.dev`, a subdomain of a domain already owned, with DNS at Cloudflare (settles O-02, confirms D-27) | No new domain to buy. `.dev` is HTTPS-only, which the stack already is | accepted |
| D-94 | The demo host is a general-purpose VPS (2 vCPU, 8 GB), shared with other personal services, each in its own Compose project with resource limits (settles O-14, replaces the 4 GB of D-26) | Inside the US$15 cap. Serverless container offerings would need the stack reworked into one image | accepted |
| D-95 | The demo is first published without a language model; answers are assembled from computed facts and say so | A local model needs about 4 GB and minutes per answer. A hosted API waits for a key and a budget (O-03 stays open) | accepted |
| D-96 | The demo's language model is Claude Haiku 5.5 through the Claude API, behind the same provider interface as the local model (settles O-03) | The calls are a classification and a short answer from Evidence already collected; the smallest current model bounds what abuse of a public page can cost. A local model needed 4 GB and minutes per answer | accepted |
| D-97 | Calls to the Claude API run with thinking turned off | The output budget is a few hundred tokens, which thinking would share, and the reasoning that matters is done by code before the call | accepted |
| D-98 | Only the worker receives the model's key, read on the host from a file outside the repository and outside the deployed directory | The worker is the only process that calls the model. The API and the frontend are the processes visitors reach | accepted |
| D-99 | The interface says that a question may be sent to a language model service | With a hosted model the visitor's text leaves the host, and the page said nothing left it | accepted |
| D-100 | A visitor can delete what their session stored: questions, answers and traces, Scenario Runs, or both. Daily limits are not given back, and the request is refused while an Investigation of the session is in progress | The questions are the visitor's own text and stayed listed until the session expired. Limits that came back on clearing would not be limits; a cleared run leaves only the time it was created | accepted |
| D-101 | Anonymous work is bounded per client as well as per session: new sessions, Scenario Runs and Retrieval Lab searches have a sliding-window rate per client address, searches have a cap on how many run or wait at once, and event streams a global cap. Refusals are `429` or `503` with `Retry-After` | Sessions cost nothing to create, so per-session limits alone did not bound one visitor. One request could store up to about 13 MB of telemetry, and searches had no limit at all. Measured on 2026-12-09 | accepted |
| D-102 | The client address is read from `X-Forwarded-For` only when the deployment declares how many proxies it trusts (`trusted_proxy_hops`, 1 in the demo), and is kept only as an HMAC under a key generated per process | The header is written by whoever sends the request. Caddy 2.10 replaces it with the address it saw (checked on 2026-12-09). No address is stored or logged | accepted |
| D-103 | The deployment has daily totals of sessions and Scenario Runs, counted in `quota_ledger` and checked in the transaction that stores the row, like the Investigation quota | Per-client limits live in memory and reset on restart; the totals bound disk and CPU whatever the number of clients. Checking outside the insert let concurrent requests pass together | accepted |
| D-104 | The worker deletes the data of sessions that expired more than an hour ago, at most 20 per pass and once a minute, keeping a session while one of its Investigations is queued or running. Quota counters are kept for 31 days | Nothing deleted expired sessions, so the database only grew. Data of an expired session is unreachable: its token no longer resolves | accepted |

## Decision records

| ADR | Covers |
|---|---|
| [0001](adr/0001-local-first-with-hybrid-aws.md) | B-01 |
| [0002](adr/0002-bm25s-numpy-app-side-fusion.md) | B-02 |
| [0003](adr/0003-documents-by-rag-telemetry-by-tools.md) | B-03 |
| [0004](adr/0004-quality-gate-abstention-retry-budget.md) | B-04 |
| [0005](adr/0005-at-least-once-with-idempotency.md) | B-05 |
| [0006](adr/0006-modular-monolith-single-agent-graph.md) | B-06 |
| [0007](adr/0007-polling-and-sse-before-websockets.md) | B-07 |
| [0008](adr/0008-read-only-agent-human-remediation.md) | B-08 |
| [0009](adr/0009-cost-limits-opt-in-cloud.md) | B-09 |
| [0010](adr/0010-independent-sandbox-three-providers.md) | B-10 |
| [0011](adr/0011-public-vm-session-isolation.md) | B-11 |
| [0012](adr/0012-plain-sqlite-no-orm.md) | D-06 |
| [0013](adr/0013-english-only-mvp.md) | D-07 |
| [0014](adr/0014-simulated-sandbox-until-m8.md) | D-13 |
| [0015](adr/0015-rules-decide-models-write.md) | D-47, D-48, D-49 |
| [0016](adr/0016-aws-through-replays-only.md) | D-82 |

## Open

Decisions still to be taken are tracked here until settled.

| ID | Question | Needed by |
|---|---|---|
| O-06 | Are the terms of the AWS documentation compatible with indexing and with showing excerpts? | Before expanding the corpus |
| O-08 | Verification checks Citations and numbers, not whether a sentence follows from its Evidence. M7 measured only what substring checks can see (D-78). Does a model judge catch a sentence that misreads its Evidence reliably enough to be reported? | Before M9 |
| O-10 | The rerank score does not separate unanswerable from answerable queries on the holdout (D-75). What signal does: the score gap to the next candidates, agreement between BM25 and dense, or a model's answerability judgment? | Before M9 |
| O-11 | Does reranking earn its 350 ms? The holdout does not show E3 ahead of dense search alone (D-76). Needs a larger holdout or a larger corpus to decide | Before M9 |
| O-12 | A question about the documents that mentions the worker or its logs is classified as an incident and answered with a request for a Scenario Run (holdout cases hi13, hi14) | Before M9, measured on a new holdout |
| O-13 | The investigator reports `answered` when the specific thing asked cannot be read from the Evidence, although the text of the answer stays within it (hi09, hi10, hi15). The Quality Gate has no check for this | Before M9, measured on a new holdout |
| O-05 | Does the BGE reranker beat MiniLM by enough to justify the RAM? | M2 |
