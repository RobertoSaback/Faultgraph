# An independent Cloud Sandbox behind three telemetry providers

The system being observed (the Cloud Sandbox) is separate from the system observing it (FaultGraph). Telemetry reaches the agent through one contract with three implementations: simulated, replay and real. A virtual clock controls what is visible, and the agent never receives the Answer Key of a Scenario Run.

## Consequences

The agent's code path is the same whatever the Data Mode. Every Observation, answer and chart carries its Data Mode, and a replay of a real incident is still labelled replay.
