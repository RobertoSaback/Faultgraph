# Local-first, with real AWS only in a hybrid profile

FaultGraph must demonstrate real AWS without carrying a standing cloud bill. Everything is built, run and evaluated locally; real AWS exists only in the `aws-demo` Profile, operated by an authorised person for short, bounded sessions. The cost of this choice is that real telemetry is not continuously available, so the public demo depends on replays.

## Considered options

- **Fully cloud-hosted**: rejected, because it costs money every month whether or not anyone visits.
- **Local only, no AWS**: rejected, because the project would not demonstrate AWS at all.
