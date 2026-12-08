# ✅ PHASE 11 PLAN: Backend API + Role-Based Streamlit Dashboard

**Status:** Planning  
**Date:** December 8, 2026  
**Objective:** Build FastAPI backend and Streamlit frontend for BikeFlow

---

## 1. Current State Audit

### 1.1 Existing API Implementation

**Location:** `api/main.py`

**Current Status:**
- Placeholder only (empty)
- No actual endpoints implemented
- Comments suggest Phase 6 would have included API endpoints
- No authentication, authorization, or business logic

**Existing Dependencies:**
- FastAPI installed in `requirements.txt` (exists but unused)
- Pydantic available for schemas
- No existing routers, middleware, or error handling

---

### 1.2 Existing Dashboard Implementation

**Location:** `dashboard/app.py`

**Current Status:**
- Empty file (placeholder)
- No Streamlit application exists
- Streamlit installed in `requirements-services.txt`
- No authentication, navigation, or components

---

### 1.3 Database Schema and Tables

**Location:** `database/schema.sql`

**Existing Tables:**

| Table | Purpose | Key Fields |
|-------|---------|-----------|
| `stations` | Station reference data | `station_id` (TEXT PK), `station_name`, `latitude`, `longitude`, `created_at`, `updated_at` |
| `station_hourly_metrics` | Demand forecasting input | `metric_id` (BIGINT PK), `station_id`, `bucket_start`, `pickup_count`, `return_count`, `expected_pickups`, `expected_returns`, `forecast_method` |
| `station_anomalies` | Anomaly detection output | `anomaly_id`, `station_id`, `metric_id`, `detected_at`, `anomaly_type`, `observed_value`, `expected_value`, `anomaly_score`, `severity`, `description`, `evidence` (JSONB) |
| `recommendations` | Recommendation Agent output | `recommendation_id`, `source_station_id`, `target_station_id`, `priority_score`, `priority`, `suggested_bike_count`, `explanation`, `evidence` (JSONB), `status` (pending/accepted/rejected/completed) |
| `agent_runs` | Agent execution tracking | `agent_run_id` (UUID), `agent_name`, `status`, `input_window_start`, `input_window_end`, `records_processed`, `result_summary` (JSONB), `error_message` |
| `processing_runs` | Spark preprocessing tracking | `run_id`, `component`, `status`, `records_processed` |

**Missing Tables for Phase 11:**
- `users` (authentication, role management)
- `roles` (role definitions)
- `trucks` (vehicle data)
- `drivers` (driver profiles and assignments)
- `truck_routes` (route assignments and execution)
- `route_stops` (individual stops on a route)
- `route_execution_logs` (execution history)
- `realtime_metrics` (live GBFS status snapshots)

---

### 1.4 Live Station Data Integration

**Location:** `agents/realtime/api_client.py`

**Available Fields from GBFS:**
```python
@dataclass
class StationStatus:
    station_id: str
    available_bikes: int
    available_docks: int
    total_docks: int
    occupancy_percent: float
    is_operational: bool
    last_updated: datetime
```

**Data Source:**
- Citi Bike GBFS API: `https://gbfs.citibikenyc.com/gbfs/en/`
- Polling frequency: Every 10-30 seconds (configurable)
- Used by RealTimeIntegrationAgent in `agents/realtime/agent.py`

**Live Metrics Handler (`agents/realtime/metrics.py`):**
- Detects 6 types of changes:
  - SEVERE_SHORTAGE (< 5% bikes)
  - SEVERE_OVERFLOW (> 95% occupancy)
  - RAPID_DEPLETION (20+ bikes lost in 5 min)
  - RAPID_ACCUMULATION (20+ bikes gained in 5 min)
  - STATUS_CHANGE (offline/online)
  - OCCUPANCY_CHANGE (trending toward critical)
- Change severity: 0.0 - 1.0
- Triggers route re-optimization if severity ≥ 0.7 and active routes exist

---

### 1.5 Recommendation Structures

**Location:** `agents/recommendation/agent.py`

**Recommendation Output Fields:**
```python
{
    "recommendation_id": int,
    "source_station_id": str,
    "target_station_id": str,
    "suggested_bike_count": int,
    "priority": str,  # "low", "medium", "high", "critical"
    "priority_score": float,  # 0.0 - 1.0
    "explanation": str,
    "evidence": {
        "demand_component": float,
        "anomaly_component": float,
        "shortage_component": float,
        "overflow_component": float
    },
    "status": str  # "pending", "accepted", "rejected", "completed"
}
```

**Scoring Weights:**
- Demand: 25%
- Anomaly severity: 40%
- Shortage history: 20%
- Overflow history: 15%

---

### 1.6 Route Optimization Structures

**Location:** `agents/routing/routes.py`, `agents/routing/vrp.py`

**Route Data:**
```python
@dataclass
class Stop:
    station_id: str
    stop_type: str  # "pickup" or "dropoff"
    bikes_count: int
    latitude: float
    longitude: float
    priority: str

@dataclass
class Route:
    route_id: int
    truck_id: str
    stops: List[Stop]
    total_distance_km: float
    estimated_time_minutes: float
    total_bikes_to_deliver: int
    truck_capacity: int
```

**VRP Constraints:**
- Truck capacity: 100 bikes (configurable)
- Max distance: 50 km (configurable)
- Max time: 480 minutes (8 hours, configurable)
- Truck speed: 20 km/h (configurable)

---

### 1.7 Route Execution Tracking

**Location:** `agents/realtime/execution_tracker.py`

**Execution Data:**
```python
class RouteStatus(Enum):
    PENDING = "pending"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"

class StopStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    SKIPPED = "skipped"
    FAILED = "failed"

@dataclass
class StopExecution:
    stop_sequence: int
    station_id: str
    stop_type: str
    planned_bikes: int
    actual_bikes: int
    status: StopStatus
    arrival_time: Optional[datetime]
    departure_time: Optional[datetime]
    duration_minutes: float
```

---

### 1.8 Existing Authentication

**Current Status:** None

- No user authentication system exists
- No role-based access control (RBAC)
- No password hashing or token generation
- No session management

---

### 1.9 Workflow Orchestration

**Location:** `agents/workflow/orchestration.py`, `agents/workflow/kafka_integration.py`

**Available Features:**
- Workflow DAG with topological sorting
- Kafka-based event messaging
- Message format with run_id for tracing
- Agents: Demand → Anomaly → Recommendation → Routing
- Event-driven base class: `EventDrivenAgent`

---

### 1.10 Configuration System

**Location:** `config/manager.py`

**Available Configuration:**
- Loads from: environment variables → JSON file → hardcoded defaults
- Type-safe conversion with error handling
- Singleton pattern
- Sections: `app`, `demand`, `anomaly`, `recommendation`, `routing`, `database`, `kafka`, `realtime`

---

## 2. Missing Functionality

### 2.1 Database Tables Required
- [ ] `users` table (authentication)
- [ ] `roles` table (role definitions)
- [ ] `trucks` table (vehicle data)
- [ ] `drivers` table (driver profiles)
- [ ] `truck_routes` table (route assignments)
- [ ] `route_stops` table (stop details)
- [ ] `route_execution_logs` table (execution history)
- [ ] `realtime_metrics` table (live status snapshots)
- [ ] `user_sessions` table (session management, optional)

### 2.2 API Endpoints Missing
- Authentication (login, logout, current user)
- Station queries (list, detail, nearby search)
- Anomaly queries and lifecycle updates
- Recommendation approval/rejection
- Route creation and assignment
- Driver route execution (arrive, complete stop, etc.)
- Health checks

### 2.3 Streamlit Components Missing
- Login/logout UI
- Role-based navigation
- Station map with Folium/interactive map
- Anomaly dashboard
- Recommendation approval interface
- Route assignment and tracking
- Driver route execution interface
- Truck driver location tracking
- Public station search

### 2.4 Business Logic Missing
- User authentication (password hashing, JWT tokens)
- Role-based authorization (middleware)
- Truck and driver management
- Geographic distance calculations (Haversine)
- Real-time station data exposure
- Route execution API integration
- Session state management in Streamlit

---

## 3. Proposed Architecture

### 3.1 Data Flow

```
PostgreSQL (Persistent State)
  ↓
FastAPI Backend (Business Logic)
  ├── Authentication & Authorization
  ├── Database Operations
  ├── Validation & Error Handling
  ├── Health Checks
  └── Integration with Agents
  ↓
Streamlit Frontend (User Interface)
  ├── Public (Station Search)
  ├── Manager/Admin (Operations Dashboard)
  └── Driver (Route Execution)
```

### 3.2 Authentication Flow

```
User → Streamlit Login Form
  ↓
POST /api/v1/auth/login (FastAPI)
  ↓
Validate credentials → Generate JWT token
  ↓
Store token in Streamlit session state
  ↓
Add token to Authorization header for API calls
  ↓
Backend validates token for each request
```

### 3.3 Role-Based Access

| Role | Access |
|------|--------|
| **ADMIN** | Full access: users, config, monitoring, all dashboards |
| **MANAGER** | Operations: stations, recommendations, routes, anomalies, drivers |
| **DRIVER** | Only assigned routes and route execution |
| **PUBLIC** | Unauthenticated: nearby stations, public bike/dock availability |

---

## 4. New Files Required

### 4.1 Database (3 files)
- [ ] `database/migrations.sql` - Create user/role/truck/driver/route tables
- [ ] `database/seed_demo_data.py` - Populate demo accounts and test data
- [ ] `database/queries.py` - Reusable SQL query functions

### 4.2 Backend API (8+ files)
- [ ] `api/main.py` - FastAPI app setup (refactor from stub)
- [ ] `api/dependencies.py` - Dependency injection (auth, DB)
- [ ] `api/auth/` - Authentication module
  - [ ] `api/auth/models.py` - User, Role models
  - [ ] `api/auth/schemas.py` - Login, User Pydantic schemas
  - [ ] `api/auth/utils.py` - Password hashing, JWT token generation
  - [ ] `api/auth/router.py` - Login, logout, current_user endpoints
- [ ] `api/routers/` - API routers by domain
  - [ ] `api/routers/health.py` - Health checks
  - [ ] `api/routers/stations.py` - Station queries
  - [ ] `api/routers/anomalies.py` - Anomaly queries and updates
  - [ ] `api/routers/recommendations.py` - Recommendation queries and actions
  - [ ] `api/routers/routes.py` - Route management
  - [ ] `api/routers/driver.py` - Driver route execution
- [ ] `api/schemas/` - Pydantic schemas
  - [ ] `api/schemas/base.py` - Common schemas
  - [ ] `api/schemas/stations.py` - Station schemas
  - [ ] `api/schemas/routes.py` - Route schemas
  - [ ] `api/schemas/anomalies.py` - Anomaly schemas
- [ ] `api/services/` - Business logic
  - [ ] `api/services/station_service.py` - Station operations
  - [ ] `api/services/route_service.py` - Route operations
  - [ ] `api/services/driver_service.py` - Driver operations
  - [ ] `api/services/recommendation_service.py` - Recommendation operations
- [ ] `api/exceptions.py` - Custom exceptions and error handlers
- [ ] `api/middleware/` - Middleware
  - [ ] `api/middleware/auth.py` - Authentication middleware
  - [ ] `api/middleware/cors.py` - CORS configuration

### 4.3 Frontend Dashboard (10+ files)
- [ ] `dashboard/app.py` - Main Streamlit app (refactor from stub)
- [ ] `dashboard/config.py` - Streamlit config and constants
- [ ] `dashboard/api_client.py` - HTTP client for backend API
- [ ] `dashboard/auth.py` - Authentication state management
- [ ] `dashboard/pages/` - Page modules
  - [ ] `dashboard/pages/login.py` - Login page
  - [ ] `dashboard/pages/public_home.py` - Public home (station search)
  - [ ] `dashboard/pages/admin_overview.py` - Admin overview dashboard
  - [ ] `dashboard/pages/admin_stations.py` - Station map and status
  - [ ] `dashboard/pages/admin_anomalies.py` - Anomaly monitoring
  - [ ] `dashboard/pages/admin_recommendations.py` - Recommendation approval
  - [ ] `dashboard/pages/admin_routes.py` - Route management
  - [ ] `dashboard/pages/admin_trucks_drivers.py` - Truck and driver management
  - [ ] `dashboard/pages/admin_health.py` - System health monitoring
  - [ ] `dashboard/pages/driver_home.py` - Driver dashboard
  - [ ] `dashboard/pages/driver_route.py` - Driver route execution
- [ ] `dashboard/components/` - Reusable components
  - [ ] `dashboard/components/maps.py` - Map rendering
  - [ ] `dashboard/components/metrics.py` - Metric cards
  - [ ] `dashboard/components/tables.py` - Data tables
  - [ ] `dashboard/components/status_indicators.py` - Status display
- [ ] `dashboard/utils/` - Utility functions
  - [ ] `dashboard/utils/formatting.py` - Data formatting
  - [ ] `dashboard/utils/location.py` - Geolocation utilities
  - [ ] `dashboard/utils/cache.py` - Caching utilities

### 4.4 Utilities (2 files)
- [ ] `utils/geo.py` - Haversine distance calculation
- [ ] `utils/jwt.py` - JWT token utilities

### 4.5 Configuration & Docker (3 files)
- [ ] `.env.example` - Add new environment variables for auth
- [ ] `Dockerfile.api` - Build FastAPI container (may already exist)
- [ ] `Dockerfile.dashboard` - Build Streamlit container (may already exist)

### 4.6 Documentation (1 file)
- [ ] `docs/PHASE_11_IMPLEMENTATION.md` - Implementation notes

---

## 5. Files to Modify

### 5.1 Docker Compose
- [ ] `compose.yaml` - Add API and dashboard services
- [ ] `compose.yaml` - Ensure health checks for all services

### 5.2 Configuration
- [ ] `config/manager.py` - Add auth and UI configuration sections
- [ ] `.env.example` - Add JWT secret, API port, Streamlit port
- [ ] `requirements.txt` - Update FastAPI, Streamlit, JWT dependencies

### 5.3 Database
- [ ] `database/connection.py` - Ensure connection pooling works with more tables
- [ ] `database/repository.py` - Add repository methods for new tables

### 5.4 Existing Agents (No rewrites, only integration)
- These may need wrapper functions to be called from API, but NO changes to agent logic
- Recommendation Agent: expose via API
- Routing Agent: expose via API
- Route Execution Tracker: expose via API

---

## 6. Implementation Strategy

### Phase 11.1: Foundation (Days 1-2)
1. ✓ Create audit plan (this document)
2. Create database migrations for `users`, `roles`, `trucks`, `drivers`, `routes`, `execution_logs`
3. Create authentication system (password hashing, JWT)
4. Create basic FastAPI structure with health endpoint

### Phase 11.2: API Implementation (Days 3-5)
1. Implement authentication endpoints (login, logout, current_user)
2. Implement station queries (list, detail, nearby with Haversine)
3. Implement anomaly endpoints (list, update status)
4. Implement recommendation endpoints (list, approve, reject)
5. Implement route endpoints (create, assign, list, cancel)
6. Implement driver endpoints (my routes, start route, complete stop, complete route)
7. Implement health check endpoints

### Phase 11.3: Streamlit Dashboard (Days 6-8)
1. Create authentication state management
2. Create public home page (station search)
3. Create admin overview dashboard
4. Create station map with live data
5. Create anomaly monitoring dashboard
6. Create recommendation approval interface
7. Create route management interface
8. Create driver dashboard with route execution
9. Create system health dashboard

### Phase 11.4: Integration & Testing (Days 9-10)
1. Connect frontend to backend
2. Test end-to-end workflows
3. Test role-based access control
4. Test geographic queries
5. Performance testing
6. Documentation

---

## 7. Database Schema Extensions

### 7.1 Users & Authentication

```sql
CREATE TABLE users (
    user_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username VARCHAR(50) UNIQUE NOT NULL,
    email VARCHAR(100) UNIQUE NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(100),
    role_id BIGINT NOT NULL REFERENCES roles(role_id),
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE roles (
    role_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    role_name VARCHAR(50) UNIQUE NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
```

### 7.2 Trucks & Drivers

```sql
CREATE TABLE trucks (
    truck_id TEXT PRIMARY KEY,
    truck_name VARCHAR(100),
    capacity INT DEFAULT 100,
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE drivers (
    driver_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id BIGINT REFERENCES users(user_id),
    truck_id TEXT REFERENCES trucks(truck_id),
    phone_number VARCHAR(20),
    is_available BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
```

### 7.3 Routes & Execution

```sql
CREATE TABLE truck_routes (
    route_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    truck_id TEXT REFERENCES trucks(truck_id),
    driver_id BIGINT REFERENCES drivers(driver_id),
    status VARCHAR(20) DEFAULT 'pending',
    total_distance_km DOUBLE PRECISION,
    estimated_time_minutes INT,
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ
);

CREATE TABLE route_stops (
    stop_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    route_id BIGINT REFERENCES truck_routes(route_id),
    sequence INT,
    station_id TEXT REFERENCES stations(station_id),
    stop_type VARCHAR(20),  -- "pickup" or "dropoff"
    planned_bikes INT,
    actual_bikes INT,
    status VARCHAR(20) DEFAULT 'pending',
    created_at TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP
);
```

### 7.4 Real-Time Metrics

```sql
CREATE TABLE realtime_metrics (
    metric_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    station_id TEXT REFERENCES stations(station_id),
    available_bikes INT,
    available_docks INT,
    total_docks INT,
    occupancy_percent DOUBLE PRECISION,
    is_operational BOOLEAN,
    recorded_at TIMESTAMPTZ,
    source VARCHAR(50)
);
```

---

## 8. Deployment Checklist

### Pre-Deployment
- [ ] All tests pass
- [ ] Database migrations run successfully
- [ ] Demo accounts created (admin, manager, driver, public)
- [ ] Environment variables documented
- [ ] Dockerfile.api and Dockerfile.dashboard tested

### Deployment
- [ ] Docker Compose includes all services (postgres, kafka, api, dashboard)
- [ ] Health checks pass for all services
- [ ] API responds to requests
- [ ] Streamlit dashboard loads
- [ ] Authentication works end-to-end
- [ ] Role-based access is enforced

### Post-Deployment
- [ ] Load test with sample data
- [ ] Test all major workflows (public search, manager approval, driver execution)
- [ ] Verify Kafka integration
- [ ] Check logs for errors
- [ ] Document any issues

---

## 9. Key Design Decisions

### 9.1 Why Separate API and Dashboard
- **API**: Reusable, versioned, testable, can be used by mobile apps later
- **Dashboard**: Business logic stays in API, frontend is presentation-only
- **Separation**: Enables parallel development and easier maintenance

### 9.2 Why Haversine for Geographic Distance
- **Availability**: No PostGIS extension required
- **Performance**: O(1) calculation, no database query
- **Accuracy**: Sufficient for bike-sharing use case (accuracy ~0.5%)
- **Implementation**: ~10 lines of Python

### 9.3 Why Role-Based Access Control (RBAC) on Backend
- **Security**: User role cannot be forged by frontend
- **Auditability**: All decisions traced to authenticated user
- **Consistency**: Same rules apply regardless of frontend

### 9.4 Why Token-Based Authentication (JWT)
- **Stateless**: No server-side session storage needed
- **Scalability**: Works with load-balanced APIs
- **Simplicity**: Standard, well-understood approach
- **Frontend**: Works well with Streamlit session state

---

## 10. Success Criteria

### Phase 11 is complete when:

✅ **API Endpoints**
- [ ] 20+ endpoints implemented and documented
- [ ] All endpoints return appropriate HTTP status codes
- [ ] Authentication enforced on protected endpoints
- [ ] Role-based authorization working
- [ ] Swagger documentation auto-generated
- [ ] Error responses follow standard format

✅ **Streamlit Dashboard**
- [ ] Public page: Station search with live data works
- [ ] Manager page: Recommendation approval interface works
- [ ] Driver page: Route execution interface works
- [ ] Admin page: System monitoring dashboard works
- [ ] Navigation works for all roles
- [ ] Session state maintained across page changes

✅ **Database**
- [ ] All new tables created
- [ ] Relationships and constraints correct
- [ ] Indexes for performance
- [ ] Demo data loaded

✅ **Testing**
- [ ] API endpoints tested with pytest
- [ ] Authentication and authorization tested
- [ ] End-to-end workflows tested
- [ ] Nearby station search tested with Haversine

✅ **Documentation**
- [ ] API endpoints documented (Swagger)
- [ ] Database schema documented
- [ ] Deployment instructions provided
- [ ] Demo account instructions provided

✅ **Integration**
- [ ] Frontend connects to backend
- [ ] Backend connects to existing agents
- [ ] Kafka integration working
- [ ] Real-time metrics flowing

---

## 11. Next Steps

1. ✓ Audit complete (this document)
2. Create database migrations
3. Implement authentication system
4. Build FastAPI backend
5. Build Streamlit frontend
6. Integration testing
7. Documentation
8. Deployment

---

**Ready to proceed with Phase 11 implementation?**

