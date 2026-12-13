-- Apply once to an existing BikeFlow database before running the updated worker.
ALTER TABLE station_hourly_metrics
    ADD COLUMN IF NOT EXISTS baseline_confidence TEXT NOT NULL DEFAULT 'standard'
        CHECK (baseline_confidence IN ('standard', 'low', 'none'));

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
    target_date DATE,
    status TEXT NOT NULL DEFAULT 'queued' CHECK (
        status IN ('queued', 'running', 'completed', 'failed')
    ),
    attempts INTEGER NOT NULL DEFAULT 0,
    result_summary JSONB,
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

ALTER TABLE agent_executions
    ADD COLUMN IF NOT EXISTS target_date DATE;

CREATE TABLE IF NOT EXISTS workflow_request_outbox (
    execution_id UUID PRIMARY KEY REFERENCES agent_executions(execution_id),
    payload JSONB NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'published')),
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    published_at TIMESTAMPTZ
);

DO $$
BEGIN
    IF to_regclass('agent_runs') IS NOT NULL THEN
        ALTER TABLE agent_runs
            ADD COLUMN IF NOT EXISTS pipeline_id TEXT;

        CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_runs_pipeline_agent
            ON agent_runs (pipeline_id, agent_name)
            WHERE pipeline_id IS NOT NULL;
    END IF;

    IF to_regclass('recommendations') IS NOT NULL
       AND to_regclass('agent_runs') IS NOT NULL THEN
        CREATE TABLE IF NOT EXISTS recommendation_outbox (
            outbox_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
            recommendation_id BIGINT NOT NULL
                REFERENCES recommendations(recommendation_id),
            pipeline_id TEXT NOT NULL,
            agent_run_id UUID NOT NULL REFERENCES agent_runs(agent_run_id),
            payload JSONB NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending'
                CHECK (status IN ('pending', 'published')),
            attempts INTEGER NOT NULL DEFAULT 0,
            last_error TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
            published_at TIMESTAMPTZ,
            UNIQUE (recommendation_id, pipeline_id)
        );

        CREATE TABLE IF NOT EXISTS recommendation_run_items (
            agent_run_id UUID NOT NULL REFERENCES agent_runs(agent_run_id),
            recommendation_id BIGINT NOT NULL
                REFERENCES recommendations(recommendation_id),
            PRIMARY KEY (agent_run_id, recommendation_id)
        );
    END IF;
END $$;
