# Public demo

One Linux host running Docker Compose: a Caddy proxy with HTTPS in front of the frontend, the API and one worker. Visitors get an anonymous session with quotas. Nothing in this stack can reach AWS: the `public-demo` Profile refuses to start with AWS telemetry enabled, and the only real data it serves is the Replay that ships in the image.

**The demo has not been deployed to a public host.** Everything below was run on a development machine, with `localhost` as the domain and Caddy's own certificate authority. A real certificate, DNS and a real VPS are untested.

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

| Limit | Value |
|---|---|
| Investigations per session per day | 5 |
| Investigations in total per day | 200 |
| Investigations running at once | 1 |
| Seconds per Investigation | 90 |
| Scenario Runs per session per day | 10 |

Searches in the Retrieval Lab are not counted by a quota. They are bounded by the inference lock and the container's CPU limit, which means a flood of searches slows searching down for everyone and nothing else. There is no per-address rate limit in the proxy.

## Operating it

- **Is it up?** Poll `/api/v1/health/ready` from outside. It reports the database, the index and the worker separately.
- **Logs:** `docker compose -f deploy/compose.demo.yml logs -f api worker`. Requests carry an `X-Request-ID`.
- **Update:** `git pull`, then the same `up -d --build --wait`.
- **Reset:** `docker compose -f deploy/compose.demo.yml down -v` and start again.
- **Host:** keep the operating system and Docker patched; the images are rebuilt from `python:3.12-slim`, `node:24-slim` and `caddy:2.10-alpine` on every build.

## Not done

- No deployment to a public host, so no real certificate, no DNS and no measurement on VPS hardware.
- No Content-Security-Policy and no HSTS header yet. Both should be added after the site is seen working on its real domain.
- No external uptime monitor and no alerting.
- No language model in the stack.
