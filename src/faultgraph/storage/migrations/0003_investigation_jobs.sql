-- Investigations as leased jobs: integer-millisecond leases and timestamps, and a
-- heartbeat row per worker so readiness can say whether anything is consuming the queue.

DROP INDEX investigations_by_lease;
ALTER TABLE investigations DROP COLUMN lease_until;
ALTER TABLE investigations DROP COLUMN deadline;
ALTER TABLE investigations ADD COLUMN lease_until_ms INTEGER;
ALTER TABLE investigations ADD COLUMN created_at_wall_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE investigations ADD COLUMN started_at_wall_ms INTEGER;
ALTER TABLE investigations ADD COLUMN finished_at_wall_ms INTEGER;

CREATE INDEX investigations_by_lease ON investigations (status, lease_until_ms);
CREATE INDEX investigations_by_scenario_run ON investigations (scenario_run_id, status);

CREATE TABLE workers (
    id            TEXT PRIMARY KEY,
    last_seen_ms  INTEGER NOT NULL
) STRICT;
