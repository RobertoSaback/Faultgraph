-- A visitor may clear the Scenario Runs of their session. The daily limit counts runs
-- created, so a cleared run leaves the moment it was created behind, and nothing else.

CREATE TABLE cleared_scenario_runs (
    session_id          TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    created_at_wall_ms  INTEGER NOT NULL
) STRICT;

CREATE INDEX cleared_scenario_runs_by_session
    ON cleared_scenario_runs (session_id, created_at_wall_ms);
