# AWS is reached only through exported Replays

FaultGraph has no telemetry provider that reads AWS while an Investigation runs. The real lab is deployed once, an operator exports a window of its CloudWatch metrics and logs as a sanitised Replay, and the lab is destroyed. Investigations over real data run on the Replay.

## Considered options

- **A live `AwsTelemetryProvider`** behind the same interface as the simulated one. Rejected: the server would hold AWS credentials, the public demo would depend on an account that is meant not to exist, and the lab is destroyed within hours (D-15), after which the provider reads nothing.
- **Both**, the live provider for the capture session and the Replay afterwards. Rejected: the live path would be exercised once, by one person, and then be dead code with credentials handling in it.

## Consequences

- The investigator never holds cloud credentials, in any profile.
- A Replay shows only what was exported. Follow-up questions cannot fetch more telemetry than the recording holds.
- CloudWatch's granularity (one data point a minute, no per-message queue events) is part of every Replay, and the interface says which data is replayed.
- The exporter is the one piece that is not exercised against real AWS until the capture session; until then it is tested against recorded response shapes only.
