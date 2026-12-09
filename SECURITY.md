# Security

FaultGraph is a personal engineering project with a public demo. This page says what the demo protects, how, what it does not, and how to report a problem. The full list of threats and their status is in [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## Reporting a vulnerability

Use GitHub's private vulnerability reporting (**Security → Report a vulnerability** on the repository page). Please do not open a public issue with details, and do not test against the public demo: run the stack locally (`make demo-up`) instead. Reports are handled on a best-effort basis by one person.

## Supported deployment models

| Model | Intended use | Notes |
|---|---|---|
| Local (`make dev`, `make up`) | Development on one machine | Binds to `127.0.0.1`. No authentication: anyone who can reach the ports is a visitor. |
| Public demo (`deploy/compose.demo.yml`) | Anonymous visitors over HTTPS | The configuration this page describes. Profile `public-demo`. |

Not supported: exposing the local stack to a network, running several API processes behind one database (in-memory limits assume one), and any connection to a real AWS account from the application.

## Boundaries and protections

- **Entry.** Caddy is the only listening container: TLS, a 64 KB body cap, a Content-Security-Policy that admits only the demo's own origin, `X-Frame-Options DENY`, `nosniff`, HSTS.
- **Sessions.** Anonymous, one hour, a 256-bit random token in an `HttpOnly`, `Secure`, `SameSite=Lax` cookie scoped to `/api`. Only a digest of the token is stored. Every query is scoped to the session; anything else is `404`.
- **Cross-site writes.** A state-changing request whose `Origin` is not the demo's own is refused with `403`.
- **Abuse and cost.** Daily quotas per session and per deployment, checked in the same transaction that consumes them; per-client rates for new sessions, Scenario Runs and searches; caps on searches in flight, Investigations waiting and running, and open event streams; per-Investigation budgets of model calls, tool calls, corrective attempts and time. See [deploy/README.md](deploy/README.md#limits) for the values and what they do not stop.
- **The investigator.** It has read-only tools over a fixed catalogue, scoped to one session, one Scenario Run and a frozen clock. The model chooses no tool and no next step. The investigator package cannot import the store that holds the Answer Key, and a test fails the build if it does.
- **Model output.** Validated against a schema, then checked: claims must cite Evidence that was shown and state only numbers found in it. This removes some unsupported output; it does not prove that a claim follows from its Evidence.
- **Containers.** Read-only root filesystems, no capabilities, `no-new-privileges`, memory, CPU and process limits; only the database volume is writable. Models are fixed at pinned revisions in the image; nothing is downloaded at run time.
- **AWS.** The application has no AWS provider. AWS data reaches it only as a Replay, exported by the operator with a field allow-list and pattern removal, and refused at start if a forbidden pattern or a wrong checksum is found.

## Secret handling

- The model key is read from the environment by the worker only, held as a `SecretStr`, and never logged or returned. In the demo it lives in a file on the host outside the deployed directory, readable only by the deploying user.
- Use a key made for the demo, with an expiry date and a spend limit on its account.
- `.env`, `.env.*`, Terraform state and variables, keys and certificates are ignored by Git and excluded from the Docker build context.
- CI scans the whole history with gitleaks (pinned by digest) and audits dependencies. Locally:

  ```bash
  make scan-secrets   # whole history
  make scan-staged    # only what is staged
  make audit          # known vulnerabilities in locked dependencies
  ```

  To run the staged scan before every commit:

  ```bash
  printf '#!/bin/sh\nexec make scan-staged\n' > .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit
  ```

  All three run locally in Docker or through `uvx`/`pnpm`; the secret scans send nothing anywhere.

Removing a secret from the working tree does not remove it from Git history. A secret that was ever committed must be revoked, whatever the history looks like now.

## Privacy

- The demo stores what a visitor does in their session: Scenario Runs, questions, answers, traces. It is deleted an hour after the session expires, or earlier if the visitor clears it.
- Client addresses are not stored or logged. Per-client limits use an HMAC of the address under a key that exists only in the running process.
- With a hosted model configured, the question and the Evidence collected for it are sent to the model provider. The interface says so.
- Quota counters (numbers per day, no content) are kept 31 days.

## Known limitations

- Verification is lexical, not semantic. See [docs/EVALUATION.md](docs/EVALUATION.md).
- Prompt injection is contained by the design, not prevented: a tampered document can still influence wording that passes verification.
- Rate limits are applied by the application on one host. A distributed flood can use up the daily totals and make the demo refuse new work until the next day.
- The Content-Security-Policy allows inline scripts and styles, because Next.js writes them.
- No external monitoring or alerting.
