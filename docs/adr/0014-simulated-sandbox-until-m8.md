# The Cloud Sandbox is simulated until M8

Until milestone M8 the Cloud Sandbox exists only as a deterministic discrete-event simulator. The real Lambda functions, queues and tables are written and deployed in M8, once, to capture a real incident as a replay.

The specification suggested writing the order API and worker locally in M3. That was rejected because it duplicates what the simulator already provides and delays the agent.

## Consequences

The simulator is an abstraction of SQS and Lambda with limited fidelity, and nothing validates it against real AWS behaviour before M8.
