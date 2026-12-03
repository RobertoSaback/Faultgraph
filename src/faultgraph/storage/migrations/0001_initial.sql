-- Sessions and Scenario Runs

CREATE TABLE sessions (
    id          TEXT PRIMARY KEY,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
) STRICT;

CREATE TABLE scenario_runs (
    id                  TEXT PRIMARY KEY,
    session_id          TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    data_mode           TEXT NOT NULL CHECK (data_mode IN ('simulated', 'replay', 'real')),
    status              TEXT NOT NULL CHECK (status IN ('created', 'running', 'paused', 'finished', 'cancelled')),
    preset_id           TEXT,
    seed                INTEGER NOT NULL,
    engine_version      TEXT NOT NULL,
    public_config_json  TEXT NOT NULL,
    virtual_elapsed_ms  INTEGER NOT NULL DEFAULT 0,
    speed               INTEGER NOT NULL DEFAULT 1,
    last_resumed_at     TEXT,
    revision            INTEGER NOT NULL DEFAULT 0,
    created_at          TEXT NOT NULL
) STRICT;

CREATE INDEX scenario_runs_by_session ON scenario_runs (session_id, created_at);

-- The Answer Key lives apart so that no query serving the investigator can join it by accident.
CREATE TABLE scenario_answer_keys (
    scenario_run_id      TEXT PRIMARY KEY REFERENCES scenario_runs(id) ON DELETE CASCADE,
    private_config_json  TEXT NOT NULL,
    answer_key_json      TEXT NOT NULL
) STRICT;

CREATE TABLE observations (
    scenario_run_id    TEXT NOT NULL REFERENCES scenario_runs(id) ON DELETE CASCADE,
    seq                INTEGER NOT NULL,
    virtual_offset_ms  INTEGER NOT NULL,
    event_time         TEXT NOT NULL,
    resource_id        TEXT NOT NULL,
    event_type         TEXT NOT NULL,
    payload_json       TEXT NOT NULL,
    PRIMARY KEY (scenario_run_id, seq)
) STRICT;

CREATE INDEX observations_by_resource ON observations (scenario_run_id, resource_id, virtual_offset_ms);

CREATE TABLE metric_points (
    scenario_run_id    TEXT NOT NULL REFERENCES scenario_runs(id) ON DELETE CASCADE,
    resource_id        TEXT NOT NULL,
    metric             TEXT NOT NULL,
    virtual_offset_ms  INTEGER NOT NULL,
    statistic          TEXT NOT NULL,
    period_seconds     INTEGER NOT NULL,
    unit               TEXT NOT NULL,
    value              REAL,
    sample_count       INTEGER NOT NULL,
    PRIMARY KEY (scenario_run_id, resource_id, metric, statistic, virtual_offset_ms)
) STRICT;

-- Conversations and Investigations

CREATE TABLE conversations (
    id          TEXT PRIMARY KEY,
    session_id  TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL
) STRICT;

CREATE TABLE investigations (
    id                 TEXT PRIMARY KEY,
    session_id         TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    conversation_id    TEXT REFERENCES conversations(id) ON DELETE SET NULL,
    scenario_run_id    TEXT REFERENCES scenario_runs(id) ON DELETE SET NULL,
    snapshot_revision  INTEGER,
    visible_until_ms   INTEGER,
    index_version      TEXT,
    query              TEXT NOT NULL,
    status             TEXT NOT NULL CHECK (status IN (
                           'queued', 'running', 'answered', 'partial', 'insufficient_evidence',
                           'needs_clarification', 'failed', 'cancelled')),
    attempts           INTEGER NOT NULL DEFAULT 0,
    lease_token        TEXT,
    lease_until        TEXT,
    deadline           TEXT,
    cancel_requested   INTEGER NOT NULL DEFAULT 0,
    result_json        TEXT,
    created_at         TEXT NOT NULL
) STRICT;

CREATE INDEX investigations_by_session ON investigations (session_id, created_at);
CREATE INDEX investigations_by_lease ON investigations (status, lease_until);

CREATE TABLE investigation_events (
    investigation_id  TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
    seq               INTEGER NOT NULL,
    event_type        TEXT NOT NULL,
    occurred_at       TEXT NOT NULL,
    payload_json      TEXT NOT NULL,
    PRIMARY KEY (investigation_id, seq)
) STRICT;

CREATE TABLE evidence (
    investigation_id  TEXT NOT NULL REFERENCES investigations(id) ON DELETE CASCADE,
    evidence_id       TEXT NOT NULL,
    content_json      TEXT NOT NULL,
    PRIMARY KEY (investigation_id, evidence_id)
) STRICT;

-- Quotas, idempotency and Evaluation Runs

CREATE TABLE quota_ledger (
    scope                  TEXT NOT NULL,
    utc_day                TEXT NOT NULL,
    reserved_count         INTEGER NOT NULL DEFAULT 0,
    tokens_reserved        INTEGER NOT NULL DEFAULT 0,
    tokens_used            INTEGER NOT NULL DEFAULT 0,
    cost_reserved_micros   INTEGER NOT NULL DEFAULT 0,
    cost_actual_micros     INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, utc_day)
) STRICT;

CREATE TABLE idempotency_keys (
    session_id    TEXT NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    route         TEXT NOT NULL,
    key           TEXT NOT NULL,
    body_hash     TEXT NOT NULL,
    response_ref  TEXT NOT NULL,
    expires_at    TEXT NOT NULL,
    PRIMARY KEY (session_id, route, key)
) STRICT;

CREATE TABLE evaluation_runs (
    id               TEXT PRIMARY KEY,
    config_hash      TEXT NOT NULL,
    dataset_version  TEXT NOT NULL,
    index_version    TEXT NOT NULL,
    result_path      TEXT,
    status           TEXT NOT NULL,
    created_at       TEXT NOT NULL
) STRICT;
