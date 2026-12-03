# The agent is read-only; humans execute remediation

Every tool the agent can call is read-only. It holds no AWS credentials, runs no shell commands and chooses no URLs. It may recommend a remediation, but a human carries it out.

An agent that can change infrastructure turns a wrong answer into an outage, and a prompt injection in a log line into an incident.
