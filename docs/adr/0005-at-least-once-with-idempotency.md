# At-least-once delivery with idempotent processing

The Cloud Sandbox uses SQS Standard, which delivers at least once and does not guarantee order. Rather than pay for FIFO queues or pretend to exactly-once processing, the worker is idempotent: order state is written conditionally under a deterministic key, and messages that keep failing move to a dead-letter queue.

## Consequences

A redelivered message is not a duplicated order. The simulator counts processing attempts separately from completed orders, and the agent must not confuse the two.
