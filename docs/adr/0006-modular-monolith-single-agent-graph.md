# One modular monolith and one agent graph

FaultGraph is one repository with web, API and worker processes, and the investigator is a single agent implemented as an explicit state graph with specialised nodes. Some nodes call an LLM; the rest are deterministic functions. This keeps cost bounded and every transition auditable.

## Considered options

- **Multiple agents talking to each other**: rejected, because it adds cost and non-determinism without a capability the graph lacks.
- **Microservices**: rejected, because nothing here needs independent scaling or deployment.
