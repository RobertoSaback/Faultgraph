# A public VM with isolated anonymous sessions and no real AWS access

Visitors reach the demo on a single VM running Docker Compose behind HTTPS. Each visitor gets an isolated session, bounded by quotas, and the public Profile cannot instantiate the real telemetry provider at all.

## Consequences

A single VM has no high availability and will be down during maintenance. A recorded video is the fallback.
