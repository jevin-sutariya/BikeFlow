# BikeFlow Distributed Architecture Design (Phase 2)

## Architecture Overview

BikeFlow is redesigned as a **distributed microservices system** with clear service boundaries, independent scaling, and service-to-service communication patterns.

### Key Principles

1. **Service Independence** - Each service has single responsibility, can be deployed/updated independently
2. **Loose Coupling** - Services communicate via Kafka (asynchronous) or HTTP (synchronous)
3. **Configuration Management** - Centralized config service for runtime parameter updates
4. **Scalability** - Agents and API can scale independently based on load
5. **Failure Isolation** - Service failure doesn't cascade to others

---

## Service Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                    BikeFlow Distributed System                   │
├─────────────────────────────────────────────────────────────────┤
│                                                                   │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐       │
│  │  PostgreSQL  │    │    Kafka     │    │Config Service│       │
│  │  (Shared)    │    │  (Message    │    │  (Centralized│       │
│  │  Database    │    │  Broker)     │    │  Config)     │       │
│  └──────────────┘    └──────────────┘    └──────────────┘       │
│        │                     │                   │                │
│        └─────────────────────┼───────────────────┘                │
│                              │                                     │
│  ┌────────────────────────────────────────────────────────────┐  │
│  │                   Kubernetes/Docker Network                │  │
│  │                                                              │  │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │  │
│  │  │   Spark      │  │  Agents      │  │   API        │      │  │
│  │  │  Preprocess  │  │  Coordinator │  │   Server     │      │  │
│  │  │  Service     │  │  & Workers   │  │  (REST)      │      │  │
│  │  │              │  │  (1-N scale) │  │  (1-N scale) │      │  │
│  │  │  - Extract   │  │              │  │              │      │  │
│  │  │  - Validate  │  │ - Demand     │  │ - Query      │      │  │
│  │  │  - Transform │  │ - Anomaly    │  │ - Config     │      │  │
│  │  │  - Load      │  │ - Recommend  │  │ - Recommend  │      │  │
│  │  │              │  │              │  │              │      │  │
│  │  └──────────────┘  └──────────────┘  └──────────────┘      │  │
│  │        ↓                   ↓                  ↓               │  │
│  │        └───────────────────┼──────────────────┘               │  │
│  │                            │                                   │  │
│  │                   ┌────────────────┐                          │  │
│  │                   │   Kafka Events │                          │  │
│  │                   │   & Requests   │                          │  │
│  │                   └────────────────┘                          │  │
│  │                                                              │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                   │
└─────────────────────────────────────────────────────────────────┘
```

---

## Service Descriptions

### 1. PostgreSQL (Shared Database)
**Purpose:** Authoritative data store for all services  
**Responsibility:** Persist stations, metrics, anomalies, recommendations, execution history  
**Scaling:** Vertical (increase CPU/memory), consider replication for HA  
**Network:** Private network, exposed via Docker networking  

**Data Owned:**
- `stations` - Station metadata
- `station_hourly_metrics` - Observed and forecast demand
- `station_anomalies` - Detected unusual behavior
- `recommendations` - Redistribution suggestions
- `agent_runs` - Execution history
- `processing_runs` - Preprocessing history

### 2. Apache Kafka (Message Broker)
**Purpose:** Asynchronous communication between services  
**Responsibility:** Decouple request submission from processing, publish events  
**Scaling:** Horizontal (multiple brokers), topic partitioning  
**Network:** Internal broker network + external listener for external clients  

**Topics:**
- `bikeflow.pipeline.requests` - Pipeline execution requests
- `bikeflow.agent.events` - Agent lifecycle events
- `bikeflow.station-status` - Real-time station updates (Phase 7)
- `bikeflow.forecasts` - Forecast results (Phase 3)

### 3. Config Service (NEW)
**Purpose:** Centralized configuration management  
**Responsibility:** Store, validate, and serve configuration to all services  
**Scaling:** Typically 1 instance (stateless), can replicate  
**Type:** Stateless HTTP service  

**Endpoints:**
```
GET /health
GET /config/{section}
GET /config/all
POST /config/{section} (admin only)
```

**Features:**
- Load defaults from JSON
- Override with environment variables
- Validate on change
- Track configuration history
- Support feature flags

### 4. Spark Preprocessing Service
**Purpose:** Extract, transform, load (ETL) historical data  
**Responsibility:** Read raw Citi Bike CSVs, clean, aggregate, write Parquet  
**Scaling:** Horizontal (multiple Spark executors), batch job  
**Type:** Batch job container  

**Workflow:**
1. Extract CSVs from ZIP files
2. Validate required fields
3. Remove duplicates and invalid records
4. Calculate duration, net flow
5. Aggregate to hourly metrics per station
6. Write Parquet outputs
7. Load into PostgreSQL via repository

**Configuration:**
- Input directory (data/raw)
- Output directory (data/processed)
- Timezone (America/New_York)
- Validation thresholds (duration min/max)

### 5. Agents Coordinator & Workers
**Purpose:** Execute the demand → anomaly → recommendation pipeline  
**Responsibility:** Orchestrate agent execution, persist results, publish events  
**Scaling:** Horizontal (1-N worker instances), load-balanced via Kafka consumer groups  
**Type:** Long-running service  

**Components:**
- **Coordinator (LangGraph):**
  - Sequential graph: Demand → Anomaly → Recommendation
  - State management and transitions
  - Error handling and rollback

- **Demand Agent:**
  - Calculate expected pickups/returns
  - Support multiple forecasting algorithms
  - Update baselines in database

- **Anomaly Agent:**
  - Detect unusual station behavior
  - Score anomaly severity
  - Deduplication and lifecycle

- **Recommendation Agent:**
  - Find surplus/deficit pairs
  - Calculate priority scores
  - Respect geographic and capacity constraints

**Workflow:**
1. Poll Kafka for `pipeline.requested` events
2. Create agent_run records
3. Execute Demand Agent
4. Execute Anomaly Agent (depends on Demand)
5. Execute Recommendation Agent (depends on Anomaly)
6. Publish `agent.completed` events for each stage
7. Publish `pipeline.completed` or `pipeline.failed`
8. Commit Kafka offset after success

### 6. API Server (NEW)
**Purpose:** REST API for external clients (dashboard, mobile, etc.)  
**Responsibility:** Query system state, provide recommendations, manage configuration  
**Scaling:** Horizontal (1-N instances), load-balanced  
**Type:** FastAPI service  

**Key Endpoints:**
```
GET /health
GET /stations
GET /stations/{station_id}/demand
GET /stations/{station_id}/anomalies
GET /recommendations
GET /config
POST /pipelines (trigger new pipeline run)
GET /pipelines/{pipeline_id} (status)
```

**Features:**
- Stateless (all data from PostgreSQL)
- Rate limiting per client
- Authentication/authorization (future)
- Request validation
- Error handling with proper HTTP status codes

---

## Service Communication Patterns

### Asynchronous (Kafka)
**Use for:** Decoupled, fire-and-forget operations

```
Coordinator: publish("pipeline.requested", {pipeline_id, workflow})
                        ↓
Worker: consume("pipeline.requested")
        execute agents
        publish("agent.completed", stage=demand, results)
        publish("agent.completed", stage=anomaly, results)
        publish("agent.completed", stage=recommendation, results)
        publish("pipeline.completed", pipeline_id)
                        ↓
Monitor: consume("pipeline.completed")
         log event, send notification
```

**Advantages:**
- Decouples request from execution
- Allows multiple workers to scale
- Enables event replay/debugging
- No tight timing dependencies

### Synchronous (HTTP)
**Use for:** Query operations, immediate responses

```
Client: GET /recommendations
                ↓
API Server: SELECT from PostgreSQL
                ↓
Client: Returns JSON response
```

**Advantages:**
- Simple request/response pattern
- Immediate feedback
- RESTful interface
- Easy to cache

---

## Deployment Model

### Docker Compose (Development)
All services run in one compose file:
```yaml
services:
  postgres
  kafka
  config-service
  spark-preprocess (profile: preprocess)
  agents-worker
  api-server
```

**Usage:**
```bash
# Start infrastructure
docker compose up -d postgres kafka config-service

# Run preprocessing
docker compose run --rm spark-preprocess

# Start workers
docker compose up -d agents-worker api-server

# View logs
docker compose logs -f agents-worker
```

### Kubernetes (Production)
Each service becomes a Deployment:
```
Deployment: postgres (1 replica, persistent volume)
Deployment: kafka (1+ replicas, clustered)
Deployment: config-service (1-3 replicas)
Deployment: spark-preprocess (1 job, runs once)
Deployment: agents-worker (N replicas, Kafka consumer group)
Deployment: api-server (N replicas, load-balanced)
```

**Service Mesh:** Consider Istio for:
- Traffic management
- Security policies
- Observability

---

## Configuration Management

### Configuration Hierarchy

```
1. Environment Variables (highest priority)
   ↓
2. Config Service API
   ↓
3. config/defaults.json
   ↓
4. Hardcoded defaults (lowest priority)
```

### Config Service Integration

Each service on startup:
```python
1. Load ConfigManager()
2. Query GET /config/all from config-service
3. Merge with environment variables
4. Validate all parameters
5. Start application
```

If config-service unavailable:
```python
1. Load from defaults.json
2. Apply environment variable overrides
3. Warn user about degraded config management
4. Continue with defaults
```

---

## Network Architecture

### Docker Network (compose.yaml)
```
bikeflow (custom bridge network)
├── postgres:5432 (internal only)
├── kafka:9092 (internal), :29092 (external)
├── config-service:8000
├── spark-preprocess:7077 (Spark master)
├── agents-worker (connects to: postgres, kafka, config-service)
└── api-server:8080 (external)
```

### Kubernetes Service Mesh (Istio)
```
Services:
├── postgres-service
├── kafka-service
├── config-service
├── agents-worker-service (N replicas)
└── api-service (N replicas)

Virtual Services:
├── agents-worker (round-robin, 3 replicas)
└── api-service (round-robin, 3 replicas)
```

---

## Failure Scenarios

### Scenario 1: PostgreSQL Unavailable
**Impact:** All services blocked  
**Recovery:**
1. Services retry with exponential backoff
2. Queue requests in Kafka (non-blocking)
3. Restore PostgreSQL from backup
4. Resume processing

### Scenario 2: Kafka Unavailable
**Impact:** Cannot request pipelines, lose events  
**Recovery:**
1. Services log requests locally
2. Resume when Kafka recovers
3. Catch-up processing

### Scenario 3: One Agent Worker Dies
**Impact:** Current pipeline fails, next pipeline succeeds  
**Recovery:**
1. Kubernetes restarts container
2. Next Kafka consumer group takes over
3. Failed pipeline visible in logs

### Scenario 4: Config Service Unavailable
**Impact:** Services use last known config  
**Recovery:**
1. Fallback to config/defaults.json
2. Apply environment variables
3. Services remain operational (non-blocking failure)

---

## Scaling Considerations

### Demand Agent (CPU-bound)
- 1 per pipeline (sequential, cannot parallelize)
- Optimize SQL queries
- Use partitioned tables for large datasets

### Anomaly Agent (CPU-bound)
- 1 per pipeline (depends on Demand output)
- Parallelize by station if needed
- Consider streaming for real-time mode

### Recommendation Agent (CPU-bound)
- 1 per pipeline (depends on Anomaly output)
- Optimize distance calculations (vectorize if needed)
- Parallelize by snapshot if multiple snapshots

### API Server (I/O-bound)
- Scale to 1-N instances
- Each instance can handle 100+ concurrent requests
- Database connection pool management critical
- Cache frequently accessed data (Redis, future)

### Coordinator (I/O-bound, event-driven)
- Scale to 1-N workers
- Kafka consumer group auto-rebalances
- One worker per partition for ordering
- Publish events asynchronously (don't block)

---

## Monitoring and Observability

### Metrics to Track

**Service Health:**
- Container CPU/memory usage
- Kafka consumer lag
- Database connection pool utilization
- API response times

**Pipeline Performance:**
- Pipeline execution time (per stage)
- Records processed per agent
- Error rates and types
- Anomaly detection rate

**Data Quality:**
- Forecast accuracy vs actual
- Anomaly precision/recall
- Recommendation acceptance rate

### Logging Strategy

Each service logs to:
1. Console (via Docker logs)
2. Centralized logging (ELK Stack, future)
3. Structured logs with context (service, pipeline_id, agent)

### Health Checks

```yaml
Services:
  postgres: pg_isready -U postgres
  kafka: bin/kafka-topics.sh --list
  config-service: GET /health
  api-server: GET /health
  agents-worker: Kafka consumer lag = 0
```

---

## Implementation Roadmap (Phase 2+)

**Phase 2 (Foundation):**
- ✓ Configuration system (config/manager.py)
- ✓ Logging framework (utils/logging_config.py)
- ✓ Database improvements (connection pooling)
- ✓ Shared utilities (validators)

**Phase 3-5 (Agents & Config):**
- Integrate config system into agents
- Add multiple forecasting algorithms
- Dynamic anomaly thresholds
- Configuration API endpoints

**Phase 6 (API Server):**
- FastAPI service implementation
- Endpoints for queries and configuration
- Error handling and validation
- Authentication/rate limiting

**Phase 7+ (Advanced):**
- Real-time Kafka consumers
- Config Service as separate container
- Kubernetes deployment manifests
- Monitoring and observability

---

## References

- **Configuration Pattern:** Externalized Configuration
- **Service Communication:** Event Sourcing + Synchronous API
- **Scaling Pattern:** Horizontal scaling with consumer groups
- **Data Management:** Database per service (future), currently shared
- **Deployment:** 12-Factor App principles
