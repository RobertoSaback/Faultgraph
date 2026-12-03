# Documents go through retrieval; telemetry goes through tools

Documentation and runbooks change slowly and are searched by meaning, so they are chunked and indexed. Metrics, logs and queue state change constantly and are queried by resource and time window, so they are read through structured, read-only tools. Telemetry is never embedded into the index.

Indexing every log line would make the index stale within seconds and would let similarity search stand in for an exact time-window query.
