# Rules decide the path; the model writes two objects

In the investigator, a language model produces exactly two things: the rewrite of the question (intent and search queries) and the draft of the answer. Which tools run, whether the evidence is sufficient, what to try next, which claims survive and what the limitations are is decided by code.

The guide allowed a model-driven planner, a model-driven corrective planner and a model judge. They were left out because the development model is a 4-billion-parameter model on a CPU: each call costs 20 to 140 seconds, and a small model that plans can plan its way out of looking at the system. Code also computes facts from the Observations (Signals), so an investigation still ends with cited Findings when no model is reachable or when nothing a model wrote survives verification.

## Consequences

The investigator handles the intents and failure shapes its rules know about and nothing else. A new kind of incident needs new rules in the planner, the signals and the gate.

Verification is deterministic: a Citation must point at Evidence that was shown, and a number must appear in the cited Evidence. It does not check that a sentence follows from its Evidence. A model judge for that is deferred to M7, where it can be validated against annotated cases.
