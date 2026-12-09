-- =========================================================
-- BikeFlow Phase 11: User & Role Management, Trucks & Drivers, Routes & Execution
-- PostgreSQL Migration
-- =========================================================

-- =========================================================
-- 1. ROLES (Base table for RBAC)
-- =========================================================

CREATE TABLE IF NOT EXISTS roles (
    role_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_name VARCHAR(50) UNIQUE NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

-- Insert default roles
INSERT INTO roles (role_name, description) VALUES
    ('admin', 'Full system access and administration'),
    ('manager', 'Operational access to stations, recommendations, and routes'),
    ('driver', 'Route execution and tracking'),
    ('public', 'Public access to station information')
ON CONFLICT (role_name) DO NOTHING;


-- =========================================================
-- 2. USERS (Authentication & Authorization)
-- =========================================================

CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(100),
    role_id BIGINT NOT NULL REFERENCES roles(role_id),
    is_active BOOLEAN DEFAULT true,
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);
CREATE INDEX IF NOT EXISTS idx_users_role_id ON users(role_id);


-- =========================================================
-- 3. TRUCKS (Vehicle Management)
-- =========================================================

CREATE TABLE IF NOT EXISTS trucks (
    truck_id TEXT PRIMARY KEY,
    truck_name VARCHAR(100),
    capacity INT DEFAULT 100 CHECK (capacity > 0),
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);


-- =========================================================
-- 4. DRIVERS (Driver Profiles & Assignment)
-- =========================================================

CREATE TABLE IF NOT EXISTS drivers (
    driver_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT NOT NULL UNIQUE REFERENCES users(user_id) ON DELETE CASCADE,
    truck_id TEXT REFERENCES trucks(truck_id),
    phone_number VARCHAR(20),
    is_available BOOLEAN DEFAULT true,
    total_routes_completed INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_drivers_user_id ON drivers(user_id);
CREATE INDEX IF NOT EXISTS idx_drivers_truck_id ON drivers(truck_id);
CREATE INDEX IF NOT EXISTS idx_drivers_is_available ON drivers(is_available);


-- =========================================================
-- 5. TRUCK ROUTES (Route Assignments & Tracking)
-- =========================================================

CREATE TABLE IF NOT EXISTS truck_routes (
    route_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    truck_id TEXT NOT NULL REFERENCES trucks(truck_id),
    driver_id BIGINT REFERENCES drivers(driver_id),
    status VARCHAR(20) DEFAULT 'pending'
        CHECK (status IN ('pending', 'active', 'paused', 'completed', 'failed', 'cancelled')),
    total_distance_km DOUBLE PRECISION,
    estimated_time_minutes INT,
    total_bikes_to_deliver INT DEFAULT 0,
    total_bikes_to_collect INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_truck_routes_truck_id ON truck_routes(truck_id);
CREATE INDEX IF NOT EXISTS idx_truck_routes_driver_id ON truck_routes(driver_id);
CREATE INDEX IF NOT EXISTS idx_truck_routes_status ON truck_routes(status);
CREATE INDEX IF NOT EXISTS idx_truck_routes_created_at ON truck_routes(created_at DESC);


-- =========================================================
-- 6. ROUTE STOPS (Individual Stops on a Route)
-- =========================================================

CREATE TABLE IF NOT EXISTS route_stops (
    stop_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    route_id BIGINT NOT NULL REFERENCES truck_routes(route_id) ON DELETE CASCADE,
    sequence INT NOT NULL CHECK (sequence > 0),
    station_id TEXT NOT NULL REFERENCES stations(station_id),
    stop_type VARCHAR(20) NOT NULL
        CHECK (stop_type IN ('pickup', 'dropoff')),
    planned_bikes INT NOT NULL CHECK (planned_bikes >= 0),
    actual_bikes INT,
    status VARCHAR(20) DEFAULT 'pending'
        CHECK (status IN ('pending', 'in_progress', 'completed', 'skipped', 'failed')),
    arrival_time TIMESTAMPTZ,
    departure_time TIMESTAMPTZ,
    duration_minutes DOUBLE PRECISION,
    notes TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_route_stops_route_id ON route_stops(route_id);
CREATE INDEX IF NOT EXISTS idx_route_stops_station_id ON route_stops(station_id);
CREATE INDEX IF NOT EXISTS idx_route_stops_status ON route_stops(status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_route_stops_sequence ON route_stops(route_id, sequence);


-- =========================================================
-- 7. ROUTE EXECUTION LOGS (Historical Records)
-- =========================================================

CREATE TABLE IF NOT EXISTS route_execution_logs (
    execution_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    route_id BIGINT NOT NULL REFERENCES truck_routes(route_id) ON DELETE CASCADE,
    event_type VARCHAR(50) NOT NULL,
    -- Examples: "route_started", "stop_arrived", "stop_completed", "route_completed", "error"
    event_timestamp TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    details JSONB,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_execution_logs_route_id ON route_execution_logs(route_id);
CREATE INDEX IF NOT EXISTS idx_execution_logs_event_type ON route_execution_logs(event_type);
CREATE INDEX IF NOT EXISTS idx_execution_logs_timestamp ON route_execution_logs(event_timestamp DESC);


-- 7a. AGENT EXECUTIONS (Dashboard-requested asynchronous work)
CREATE TABLE IF NOT EXISTS agent_executions (
    execution_id UUID PRIMARY KEY,
    execution_type TEXT NOT NULL
        CHECK (execution_type IN ('demand', 'anomaly', 'recommendation', 'workflow')),
    status TEXT NOT NULL DEFAULT 'queued'
        CHECK (status IN ('queued', 'running', 'completed', 'failed')),
    requested_by BIGINT REFERENCES users(user_id),
    retry_of UUID REFERENCES agent_executions(execution_id),
    attempts INTEGER NOT NULL DEFAULT 0,
    result_summary JSONB,
    error_message TEXT,
    queued_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE INDEX IF NOT EXISTS idx_agent_executions_queued_at
ON agent_executions(queued_at DESC);

CREATE UNIQUE INDEX IF NOT EXISTS idx_agent_executions_one_active_type
ON agent_executions(execution_type)
WHERE status IN ('queued', 'running');


-- =========================================================
-- 8. REALTIME METRICS (Live Station Status Snapshots)
-- =========================================================

CREATE TABLE IF NOT EXISTS realtime_metrics (
    metric_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id TEXT NOT NULL REFERENCES stations(station_id),
    available_bikes INT NOT NULL CHECK (available_bikes >= 0),
    available_docks INT NOT NULL CHECK (available_docks >= 0),
    total_docks INT NOT NULL CHECK (total_docks > 0),
    occupancy_percent DOUBLE PRECISION,
    is_operational BOOLEAN DEFAULT true,
    recorded_at TIMESTAMPTZ NOT NULL,
    source VARCHAR(50),  -- "gbfs", "simulation", etc.
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_realtime_metrics_station_time ON realtime_metrics(station_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_realtime_metrics_recorded_at ON realtime_metrics(recorded_at DESC);


-- =========================================================
-- 9. ANOMALY LIFECYCLE STATUS (Existing table enhancement)
-- =========================================================

-- Update existing station_anomalies table to include lifecycle tracking
ALTER TABLE station_anomalies
ADD COLUMN IF NOT EXISTS lifecycle_status VARCHAR(50) DEFAULT 'new'
    CHECK (lifecycle_status IN ('new', 'active', 'escalated', 'resolved', 'expired'));

ALTER TABLE station_anomalies
ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ;

ALTER TABLE station_anomalies
ADD COLUMN IF NOT EXISTS resolved_by BIGINT REFERENCES users(user_id);

CREATE INDEX IF NOT EXISTS idx_anomalies_lifecycle_status ON station_anomalies(lifecycle_status);


-- =========================================================
-- 10. RECOMMENDATION LIFECYCLE (Existing table enhancement)
-- =========================================================

-- Update existing recommendations table to track approvals
ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS approved_by BIGINT REFERENCES users(user_id);

ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;

ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS rejected_by BIGINT REFERENCES users(user_id);

ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS rejected_at TIMESTAMPTZ;

ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS rejection_reason TEXT;

ALTER TABLE recommendations
ADD COLUMN IF NOT EXISTS assigned_route_id BIGINT REFERENCES truck_routes(route_id);

CREATE INDEX IF NOT EXISTS idx_recommendations_status ON recommendations(status);
CREATE INDEX IF NOT EXISTS idx_recommendations_assigned_route ON recommendations(assigned_route_id);


-- =========================================================
-- END OF MIGRATIONS
-- =========================================================
