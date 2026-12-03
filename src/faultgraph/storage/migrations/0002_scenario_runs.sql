-- Clock state in integer milliseconds, and the sources a run reports as unavailable.
-- `unavailable_json` is observable (a tool is told the source is down); what caused
-- it stays in scenario_answer_keys.

ALTER TABLE scenario_runs ADD COLUMN horizon_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE scenario_runs ADD COLUMN resumed_at_wall_ms INTEGER;
ALTER TABLE scenario_runs ADD COLUMN created_at_wall_ms INTEGER NOT NULL DEFAULT 0;
ALTER TABLE scenario_runs ADD COLUMN preset_version INTEGER;
ALTER TABLE scenario_runs ADD COLUMN unavailable_json TEXT NOT NULL DEFAULT '{}';
ALTER TABLE scenario_runs DROP COLUMN last_resumed_at;

ALTER TABLE observations ADD COLUMN channel TEXT NOT NULL DEFAULT 'log';
ALTER TABLE observations ADD COLUMN severity TEXT NOT NULL DEFAULT 'info';
ALTER TABLE observations ADD COLUMN correlation_id TEXT;
ALTER TABLE observations DROP COLUMN event_time;

CREATE INDEX observations_by_offset ON observations (scenario_run_id, virtual_offset_ms, seq);
CREATE INDEX metric_points_by_offset ON metric_points (scenario_run_id, virtual_offset_ms);
