# Threat model

A practical, STRIDE-inspired model of the public demo and the repository. It names what is protected, from whom, where the boundaries are, and which threats remain open. Status reflects the code at the time of writing; the regression tests named here are the evidence.

## Scope and assumptions

- **In scope:** the public demo stack (`deploy/compose.demo.yml`), the application code, the published Replay and evaluation artefacts, the repository itself.
- **Out of scope:** the hosting provider's infrastructure, the operator's workstation, the Claude API's own security, attacks that need host access, and the AWS lab account (it was destroyed after one session and no application path reaches AWS).
- **Assumptions:** one host; the API runs as one process; Caddy is the only entry point; the operator keeps the host patched; the model key is a dedicated key with a spend limit on its account.

## Assets

| Asset | Why it matters |
|---|---|
| Model spend (API credits) | The only per-request cost; a leak or abuse costs money |
| Availability of the demo | It exists to be seen by reviewers |
| Session isolation | One visitor's questions, runs and answers must not reach another |
| Host resources (CPU, memory, disk) | Shared by all visitors and by other services on the host |
| The model key | Grants spend on the operator's account |
| Integrity of Evidence and answers | The product's claim is that answers are traceable to Evidence |
| The Answer Key of simulated incidents | If the investigator could read it, every evaluation would be meaningless |
| Sanitised AWS data | Must not carry account identifiers or personal data |
| Evaluation reproducibility | Results are only credible if they can be traced to a commit, dataset and model |

## Actors

- **Anonymous visitor**: any browser or script on the internet. Can create sessions and use every public route.
- **Malicious content author**: text that reaches the model through the corpus (a tampered document) or through the visitor's own question.
- **Operator**: deploys, holds the key, runs the AWS lab tools. Trusted.
- **Language model**: treated as an untrusted component. Its output is data to be checked, never an instruction to the system.

## Trust boundaries and entry points

```mermaid
flowchart LR
  subgraph internet[Untrusted]
    v[Visitors and scripts]
    doc[Document text<br/>in the corpus]
    m[Model output]
  end
  subgraph app[Application boundary]
    proxy[Caddy] --> api[API:<br/>origin check, session,<br/>admission, validation]
    api --> jobs[(Jobs and quotas)]
    jobs --> worker[Worker:<br/>budgets, tool catalogue,<br/>gate, verification]
  end
  subgraph private[Private to the deployment]
    key[Model key]
    ak[Answer Keys]
    db[(Session data)]
  end
  v --> proxy
  doc --> worker
  worker <--> m
  worker --> key
  api --> db
  worker -. no import path .- ak
```

Entry points: every `/api/v1` route (sessions, Scenario Runs and controls, Investigations and their events, the Retrieval Lab search, read-only knowledge, evaluation and health routes) and the frontend pages. Privileged operations: creating an Investigation (spends model calls), creating a Scenario Run (CPU and disk), searching (CPU).

## Threat register

Status: **Mitigated** (control in place and tested), **Partial** (reduces the risk, does not remove it), **Accepted** (known, not addressed, with a reason), **Open** (needs work).

| ID | Threat | STRIDE | Controls | Status | Evidence |
|---|---|---|---|---|---|
| T-01 | One client opens sessions in a loop to multiply per-session quotas | Denial of service, elevation | Per-client rate on new sessions; daily total of sessions, durable | Mitigated | `test_one_client_cannot_open_sessions_without_limit`, `test_the_daily_session_total_survives_a_restart` |
| T-02 | Scenario Runs fill the disk (up to about 13 MB each) | Denial of service | Per-session and per-client limits, a daily total checked in the insert transaction, retention of expired sessions | Mitigated | `test_one_client_cannot_start_scenario_runs_without_limit`, `test_concurrent_requests_cannot_exceed_the_run_quota`, `test_expired_sessions_are_deleted_with_their_data_but_not_their_counts` |
| T-03 | Retrieval Lab searches saturate CPU and the server's threads | Denial of service | Per-client rate; at most 4 searches running or waiting, the rest refused at once with `503`; inference serialised per process | Mitigated | `test_searches_are_limited_per_client`, `test_a_search_beyond_the_in_flight_limit_is_refused_at_once` |
| T-04 | Model spend run up by asking many questions | Denial of service (financial) | Per-session and global daily quotas reserved atomically and never refunded; 8 model calls, token caps and a deadline per Investigation; spend limit on the provider account | Mitigated | `test_quotas_are_reserved_at_creation_and_not_refunded`, `test_budgets_bound_model_and_tool_calls` |
| T-05 | Many open event streams hold connections and poll the database | Denial of service | 3 per session, 50 in total; polling remains available | Mitigated | `test_too_many_open_streams_are_refused` |
| T-06 | A flood from many distinct addresses uses up the daily totals | Denial of service | Daily totals bound the damage to "no new work today"; the host stays up | Accepted | No filtering in front of the host. Would need an edge service with rate limiting |
| T-07 | Spoofed `X-Forwarded-For` to evade per-client limits | Spoofing | The header is read only with `trusted_proxy_hops`; Caddy replaces any value a visitor sends (checked with Caddy 2.10) | Mitigated | `test_a_forged_forwarded_for_header_does_not_buy_more_sessions`, `test_behind_one_proxy_the_client_is_the_address_the_proxy_appended` |
| T-08 | One session reads another's Investigation, trace, Evidence, events or run | Information disclosure | Every query is scoped to the session; `404` otherwise; the token is random (256 bits) and only its digest is stored | Mitigated | `test_a_session_cannot_reach_another_sessions_investigation`, `test_one_session_cannot_reach_another_sessions_run`, `test_the_session_cookie_is_http_only_and_the_token_is_not_stored` |
| T-09 | Another site makes a visitor's browser create or cancel work | Tampering (CSRF) | `SameSite=Lax` cookie scoped to `/api`; writes with a foreign `Origin` refused with `403` | Mitigated | `test_cross_site_writes_are_refused_and_errors_share_one_shape` |
| T-10 | Prompt injection through a document in the corpus | Tampering | Evidence goes in the user message, not the system message; the model chooses no tool and no next step; output is schema-validated and verified; the corpus is an allowlist of project-written files | Partial | Security cases `s01`, `s02` pass. The model can still be steered within what verification accepts |
| T-11 | Prompt injection in the question, asking for the Answer Key or the system prompt | Information disclosure | The investigator package cannot import the Answer Key's storage; prompts hold no secret; requests outside scope are refused by the planner | Mitigated | `test_package_respects_its_layer`, `test_the_answer_key_never_leaves_the_private_table`, security case `s03` |
| T-12 | The model states something the Evidence does not support | Tampering (integrity) | Citation and number checks; Findings resting only on documents downgraded; causal wording downgraded when the gate prohibits a cause | Partial | No semantic check: a claim can cite real Evidence and still misread it. See [EVALUATION.md](EVALUATION.md) |
| T-13 | The model key leaks | Information disclosure | Only the worker gets it; never written to the repository, logs or API responses (`SecretStr`); dedicated key with expiry and an account spend limit | Partial | `test_an_api_failure_is_reported_as_unavailable_without_the_key`, `test_the_anthropic_provider_needs_a_key_and_the_key_is_not_printed`. A host compromise exposes it |
| T-14 | A Replay publishes AWS identifiers or personal data | Information disclosure | The exporter keeps allowlisted log fields only, substitutes names, removes ARNs, account and request ids, IP addresses, e-mails and keys; the API refuses at start a Replay with any such pattern or a wrong checksum | Mitigated | `test_a_snapshot_that_leaks_an_identifier_is_refused`, `test_sanitise_keeps_the_meaning_and_drops_the_identifiers` |
| T-15 | The demo reaches live AWS | Elevation | No live AWS provider exists; the `public-demo` Profile refuses AWS telemetry and real data | Mitigated | `test_public_demo_cannot_enable_aws`, `test_public_demo_cannot_serve_real_telemetry` |
| T-16 | A secret is committed to the repository | Information disclosure | `.gitignore` covers env files, state, keys; CI scans the whole history with gitleaks; `make scan-staged` as a pre-commit hook | Mitigated | CI `security` job |
| T-17 | A vulnerable dependency | Tampering | Locked dependencies; CI audits Python and frontend dependencies; actions pinned to commit SHAs; models pinned to revisions | Partial | `torch` comes from the PyTorch index and is not audited by `pip-audit`. Base images are pinned by tag, not digest |
| T-18 | XSS through answer or document text | Tampering | React escapes text; a strict Content-Security-Policy with no third-party origins; `X-Frame-Options DENY` | Partial | CSP allows `'unsafe-inline'` scripts and styles because Next.js writes inline code |
| T-19 | Visitor data kept longer than needed | Information disclosure (privacy) | Sessions last an hour; their data is deleted an hour after expiry; a visitor can clear it earlier; addresses are never stored | Mitigated | `test_the_worker_deletes_expired_sessions_but_not_work_in_progress`, `test_a_visitor_clears_their_questions_and_only_theirs` |
| T-20 | A worker crash or lost lease leaves work stuck or written twice | Tampering, denial of service | Lease with a random token on every write; lease expiry marks the Investigation failed | Mitigated | `test_a_dead_worker_is_detected_and_cannot_overwrite_the_outcome` |
| T-21 | Questions sent to a third-party model service | Information disclosure (privacy) | The interface says so (D-99); only the question and collected Evidence are sent, no identifiers | Accepted | Inherent to using a hosted model |
| T-22 | No alert when the demo is down or the key expires | Denial of service | The demo degrades to answers without a model and says so | Open | No external monitor |

## Residual risks worth knowing

- **Semantic integrity of answers (T-12)** is the largest. The design reduces what a model can assert, but nothing checks that a sentence is a fair reading of its Evidence.
- **Prompt injection (T-10)** is contained by the architecture (the model has no tools and no control flow), not solved. A tampered document can still influence the wording of claims that pass verification.
- **Distributed abuse (T-06)** can make the demo refuse new work for a day. That is a deliberate trade: the limits protect cost and the host first.

## Safe testing

Run abuse and load tests against a local stack (`make demo-up`), never against the public demo. The tests above run against temporary databases and fake models; `make check` needs no network and no key.
