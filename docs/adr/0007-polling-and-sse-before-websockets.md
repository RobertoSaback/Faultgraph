# Polling and SSE before WebSockets

Progress and events reach the browser through Server-Sent Events locally and on the VM, with incremental polling as the fallback. The stream is a projection of events already persisted, so a client can reconnect with a cursor and lose nothing.

WebSockets are deferred. They add a stateful connection layer and, in a serverless deployment, their own cost and design.
