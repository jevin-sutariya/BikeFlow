-- Apply once to an existing BikeFlow database before running the updated worker.
CREATE TABLE IF NOT EXISTS anomaly_lifecycles (
    anomaly_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    metric_id BIGINT NOT NULL REFERENCES station_hourly_metrics(metric_id),
    station_id TEXT NOT NULL REFERENCES stations(station_id),
    anomaly_type TEXT NOT NULL,
    detected_at TIMESTAMP NOT NULL,
    status TEXT NOT NULL,
    consecutive_count INTEGER NOT NULL DEFAULT 1,
    last_seen_at TIMESTAMP,
    expires_at TIMESTAMP,
    escalated BOOLEAN NOT NULL DEFAULT FALSE,
    escalated_at TIMESTAMP,
    resolved_at TIMESTAMP,
    resolved_by TEXT,
    resolution_notes TEXT
);

CREATE TABLE IF NOT EXISTS agent_executions (
    execution_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    execution_type TEXT NOT NULL CHECK (
        execution_type IN ('demand', 'anomaly', 'recommendation', 'workflow')
    ),
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'completed', 'failed')
    ),
    attempts INTEGER NOT NULL DEFAULT 0,
    result_summary JSONB,
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);
