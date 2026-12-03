# A quality gate decides whether the agent may answer

Before any answer is generated, a gate checks whether the collected Evidence is sufficient for the kind of claim being made. It can accept, request a corrective search, ask for clarification, or abstain. Mandatory rules are code; an LLM judge is optional and never overrides them.

Corrective work is bounded: at most 2 corrective retries, 6 tool calls and a fixed deadline per Investigation. These numbers are starting points to calibrate on the development set, not measured results.

## Consequences

Abstaining is a valid, successful outcome. The interface and the evaluation both have to treat it that way.
