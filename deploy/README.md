# Public demo

One Linux host running Docker Compose: a Caddy proxy with HTTPS in front of the frontend, the API and one worker. Visitors get an anonymous session with quotas. Nothing in this stack can reach AWS: the `public-demo` Profile refuses to start with AWS telemetry enabled, and the only real data it serves is the Replay that ships in the image.

The demo is deployed at <https://faultgraph.robertosaback.dev>. The sections up to "Measured on the public host" describe what was run on a development machine first, with `localhost` as the domain and Caddy's own certificate authority.

## What runs

| Service | Image | Published | Memory limit |
|---|---|---|---|
| `proxy` | `caddy:2.10-alpine` | 80, 443 | 128 MB |
| `web` | Next.js standalone | no | 384 MB |
| `api` | Python, with the embedding and reranking models and the index built in | no | 1500 MB |
| `worker` | same image as `api` | no | 1200 MB |

- Every container drops all capabilities and cannot gain privileges. `api`, `worker` and `web` have a read-only filesystem; the database is the only writable volume.
- The models are downloaded at their pinned revisions when the image is built. At run time the containers download nothing (`HF_HUB_OFFLINE=1`).
- `/api/*` goes from the proxy straight to the API, so server-sent events are not buffered. Request bodies are capped at 64 KB.
- The session cookie is `Secure`, `HttpOnly` and `SameSite=Lax`. A state-changing request from another origin gets `403`.
- The database holds anonymous sessions, Scenario Runs and Investigations. It is disposable: there is no backup, and `docker compose down -v` resets the demo.

## Measured on a development machine

Run of 2026-12-04, containers limited to 2 CPUs each, no language model (answers assembled from computed facts):

| | |
|---|---|
| Image sizes | `api` 2.5 GB, `web` 0.4 GB |
| Memory after 256 searches, 8 at a time | `api` 616 MB, `worker` 389 MB, `web` 37 MB, `proxy` 40 MB: about 1.1 GB |
| Hybrid search with reranking, one at a time | 0.5 s |
| The same, 8 at a time | 3.9 s median, about 2 searches a second in total |
| Investigation of the recorded AWS incident | 1.6 s from request to answer |
| Browser tests through the proxy | 5 of 5 |

Two things the measurement changed:

- Concurrent searches were slower than queued ones (four at a time took 9 s each), because each inference already uses every core the container has. Inference now runs one at a time per process.
- The API's memory grew past 1 GB under load. With `MALLOC_ARENA_MAX=2` it stays near 620 MB.

These numbers come from a desktop CPU. A VPS core is slower, usually by a factor of two or more, and shared. Measure again on the real host before trusting them.

## Sizing

Without a language model the stack needs about 1.1 GB plus the operating system and Docker: **2 GB of RAM is the floor, 4 GB leaves room** for builds on the host and for load. Disk: 10 GB is enough for the images and logs (logs are capped at 30 MB per container).

A local language model changes this. `qwen3:4b` through Ollama needs roughly 4 GB more and took about two minutes per answer on a desktop CPU, so it needs an 8 GB host and a longer `FAULTGRAPH_MAX_INVESTIGATION_SECONDS` than the 90 s set here. Which model serves the demo, if any, is still open (O-03).

## Deploy

On a host with Docker and the repository checked out:

1. Point a DNS `A` record (and `AAAA` if the host has IPv6) at the host.
2. Open ports 80 and 443 to the world, SSH only to your own address, and nothing else.
3. Start it:

   ```bash
   FAULTGRAPH_DOMAIN=demo.example.com docker compose -f deploy/compose.demo.yml up -d --build --wait
   ```

   Building needs about 4 GB of free RAM and several minutes, most of it PyTorch. On a 2 GB host, build the images elsewhere and load them.
4. Check it: `curl https://demo.example.com/api/v1/health/ready` must report `"profile":"public-demo"` with every component `ok`.

To try it on your own machine: `make demo-up`, then open `https://localhost:8443` and accept Caddy's local certificate. `make demo-down` removes it.

## Limits

Set in `deploy/compose.demo.yml`, overridable from the environment:

| Limit | Value | Kept in |
|---|---|---|
| Investigations per session per day | 5 | SQLite |
| Investigations in total per day | 200 | SQLite |
| Investigations queued or running at once | 10 | SQLite |
| Investigations running at once | 1 | worker |
| Seconds per Investigation | 90 | worker |
| Model calls per Investigation | 8 | worker |
| Scenario Runs per session per day | 10 | SQLite |
| Scenario Runs in total per day | 500 | SQLite |
| Sessions in total per day | 5000 | SQLite |
| New sessions per client per hour | 30 | API memory |
| Scenario Runs per client per hour | 30 | API memory |
| Searches per client per minute | 20 | API memory |
| Searches running or waiting at once | 4 | API memory |
| Open event streams, in total / per session | 50 / 3 | API memory |
| Request body | 64 KB | proxy |

A request over a limit gets `429` (or `503` when the service is momentarily full) with a `Retry-After` header, in the same error shape as every other error.

- **Daily totals** are counted in the database, in the same transaction that stores the session, run or Investigation, so concurrent requests cannot exceed them and a restart does not reset them. Deleting a session's data does not give anything back.
- **Per-client limits** live in the API process and reset when it restarts. They are correct only because the API runs as one process; with several, each would count separately. A client is the address the proxy saw: Caddy replaces any `X-Forwarded-For` a visitor sends, and the API reads that header only because the Compose file sets `FAULTGRAPH_TRUSTED_PROXY_HOPS=1`. Without the proxy, set it to 0.
- **Sizing the totals:** the largest custom Scenario Run stores about 13 MB and takes about 0.4 s to simulate (measured on 2026-12-09); a Preset stores well under 1 MB. 500 runs a day of the largest kind would be about 6.5 GB, which the retention below deletes within hours, not days.

What the limits do not stop: many clients with distinct addresses, each staying under its rate, can still use up a daily total. That makes the demo refuse new work for the rest of the day; it does not exhaust the host. Stopping a distributed flood needs filtering in front of the host, which this stack does not have.

## Data kept

- A session lasts an hour. The worker deletes the data of sessions that expired more than an hour before, with their runs, telemetry, questions, answers, traces and Evidence, except while one of their Investigations is still queued or running. It does this once a minute, 20 sessions at a time.
- Quota counters (a count per day, no content) are kept 31 days.
- Client addresses are never written to the database or the logs. Per-client limits key on an HMAC of the address under a key generated when the API starts.
- Caddy's access logging is not enabled in the Caddyfile. Container logs rotate at 3 files of 10 MB.

## Operating it

- **Is it up?** Poll `/api/v1/health/ready` from outside. It reports the database, the index and the worker separately.
- **Logs:** `docker compose -f deploy/compose.demo.yml logs -f api worker`. Requests carry an `X-Request-ID`.
- **Update:** `git pull`, then the same `up -d --build --wait`.
- **Reset:** `docker compose -f deploy/compose.demo.yml down -v` and start again.
- **Host:** keep the operating system and Docker patched; the images are rebuilt from `python:3.12-slim`, `node:24-slim` and `caddy:2.10-alpine` on every build.

## Measured on the public host

The demo runs at <https://faultgraph.robertosaback.dev> on a VPS with 2 vCPU and 8 GB, measured on 2026-12-05 at commit `616a439`, without a language model.

| What | Result |
|---|---|
| Image build on the host | completed; api 2.55 GB, web 382 MB |
| Certificate | issued by Let's Encrypt on first start; HTTP redirects to HTTPS |
| Memory at rest | api 513 MB, worker 430 MB, web 51 MB, proxy 23 MB; 6.1 GB of the host still available |
| Hybrid search with reranking, on the host | 0.58 to 0.63 s (4 requests) |
| The same search from a client about 180 ms away, new connection each time | 1.2 to 1.5 s (6 requests) |
| 8 searches at once, from that client | 1.5 to 5.8 s; they are answered one at a time (D-89) |
| Browser tests against the public address | 5 of 5 pass, and no page logs an error under the Content-Security-Policy |

The host was prepared by hand: unattended security upgrades, SSH by key only, a firewall that admits only SSH, HTTP and HTTPS, swap, Docker from its official repository, and an unprivileged user that runs the stack. The code is sent with `git archive` over SSH, so the host holds no repository credential and only committed code is deployed.

## Language model

The worker can call Claude Haiku 5.5 through the Claude API (D-96). It is off unless the deploying user has an environment file outside the deployed directory, readable only by that user (`scripts/deploy-demo.sh` reads `~/faultgraph.env`), with:

```
FAULTGRAPH_LLM_PROVIDER=anthropic
FAULTGRAPH_ANTHROPIC_API_KEY=<the key>
```

`make demo-deploy` appends that file to the environment Compose reads. The key reaches the worker only (D-98) and is never written to the repository. Set a spend limit on the API account as well: the demo's own bound is its quotas, at most 8 model calls per Investigation and 200 Investigations a day. Use a key made for the demo alone, with an expiry date, so that a leak is contained and rotation is routine.

With the provider off, or when a call fails or is declined, the investigator falls back to keyword rules for classification and to answers assembled from computed facts, and the trace says which happened.

## Not done

- No external uptime monitor and no alerting.
- When the model key expires or the account's spend limit is reached, the demo answers without the model, and says so in each answer, until a new key is deployed. Nothing alerts on it.
- Rate limits are applied by the API, not in front of the host; see [Limits](#limits) for what they do not stop.
- Updating the host is one command run by hand, `make demo-deploy HOST=... DOMAIN=...`; nothing deploys on merge.
