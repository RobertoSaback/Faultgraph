-- A Scenario Run may reproduce a Replay instead of a simulation. Real telemetry has its
-- own metric period (CloudWatch publishes per minute), so the period is kept per run.

ALTER TABLE scenario_runs ADD COLUMN replay_id TEXT;
ALTER TABLE scenario_runs ADD COLUMN metric_period_s INTEGER NOT NULL DEFAULT 10;
