# BikeFlow - Distributed AI-Based Bike-Sharing Management System

**Course:** Distributed Systems Design (DSD)  
**Documentation verified:** December 9, 2026

> **Audit warning:** The current agent pipeline has confirmed configuration,
> SQL, and anomaly-schema incompatibilities. Do not run agents against valuable
> data until these are corrected and verified in an isolated database. Existing
> historical outputs do not prove the current pipeline works. See the
> [infrastructure audit](docs/INFRASTRUCTURE_AUDIT_2026.md) for evidence,
> monitoring limits, and outstanding work. Older completion reports describe
> earlier milestones and must not be interpreted as current verification.

BikeFlow combines historical NYC Citi Bike analysis with a public live station directory. Demand, anomaly, and recommendation agents are coordinated by LangGraph and Kafka, with PostgreSQL as the durable store. A FastAPI service exposes public station data and role-protected operations; a Streamlit dashboard provides public map/station views and authenticated manager and driver workflows.

## Table of Contents

- [1. Project Overview](#1-project-overview)
- [2. Technology Stack](#2-technology-stack)
- [3. Repository Structure](#3-repository-structure)
- [4. System Architecture and Workflow](#4-system-architecture-and-workflow)
- [5. Agent Documentation](#5-agent-documentation)
- [6. LangGraph and Kafka Integration](#6-langgraph-and-kafka-integration)
- [7. PostgreSQL Database Design](#7-postgresql-database-design)
- [8. Data Pipeline and Dataset](#8-data-pipeline-and-dataset)
- [9. Docker and Containerization](#9-docker-and-containerization)
- [10. Environment Variables and Setup](#10-environment-variables-and-setup)
- [11. Issues Encountered and Solutions](#11-issues-encountered-and-solutions)
- [12. Execution Commands and Examples](#12-execution-commands-and-examples)
- [13. Current Implementation Status](#13-current-implementation-status)
- [14. Testing and Validation](#14-testing-and-validation)
- [15. Architecture Decisions and Limitations](#15-architecture-decisions-and-limitations)
- [16. Git and Branch Information](#16-git-and-branch-information)

---

## 1. Project Overview

### Problem statement

Bike-sharing operators must balance bicycle availability across stations. Historical trip records reveal recurring station-hour demand patterns, while live Citi Bike GBFS data can show current station availability. BikeFlow separates those sources: historical analysis proposes redistribution actions, and the public station directory displays live availability when the feed provides it.

Live GBFS data is fetched for the public station experience; it is not currently persisted as periodic `realtime_metrics` snapshots. Missing live values are shown as unavailable, not inferred from historical trip data.

### Objectives

- Ingest and validate historical Citi Bike CSV data.
- Derive cleaned trips, pickup/return events, station records, and hourly station metrics.
- Store source and analytical data in PostgreSQL.
- Calculate historical weekday/hour demand baselines.
- Detect unusual pickup and return behavior.
- Rank nearby surplus-to-deficit station pairs.
- Execute the three agents sequentially through LangGraph.
- Decouple workflow requests and execution-event reporting through Kafka.
- Preserve agent lifecycle, input range, records processed, summaries, and errors in PostgreSQL.
- Queue individual agent stages or a full workflow from the authenticated dashboard.
- Browse current Citi Bike stations on a public map and directory.
- Review operational metrics, anomalies, recommendations, routes, and service health by role.
- Generate manager-approved redistribution routes for active trucks.

### Stakeholders and capabilities

The primary stakeholders are course evaluators, public riders, operators, drivers, developers, and analysts. The implemented system can:

- Show public station locations and current GBFS availability, with historical IDs mapped only when a unique name-and-coordinate match is found.
- Show station-level historical pickup and return counts separately from current availability.
- Estimate expected station demand from earlier comparable observations.
- Flag statistically unusual station-hours.
- Suggest a limited number of pending redistribution actions.
- Record and inspect agent-run and queued-execution outcomes.
- Publish workflow progress as Kafka events.
- Review and approve recommendations, generate routes, and let drivers view assigned stops.

### Why a distributed multi-agent design

The agents have separate responsibilities and data lifecycles:

- Demand analysis creates baselines.
- Anomaly detection depends on those baselines.
- Recommendation generation consumes both baselines and anomaly signals.

LangGraph maintains workflow state and node transitions. Kafka receives pipeline requests and publishes lifecycle events without implementing the numerical workflow itself. PostgreSQL is the authoritative persisted state. Docker packages the database, broker, preprocessing, and worker runtimes into a reproducible environment.

---

## 2. Technology Stack

| Technology | Role in BikeFlow |
|---|---|
| Python 3.11 | Agents, API, dashboard, Spark entry points, database access, and Kafka integration |
| Apache Spark 4.3 / PySpark | Extracts and cleans trip CSV data, creates events and station-hour aggregates, and writes Parquet |
| Apache Kafka 4.4.0 | Carries pipeline requests and workflow/agent event messages |
| confluent-kafka | Python Kafka producer and consumer implementation |
| PostgreSQL 16 | Stores historical analytics, users/roles, trucks/drivers, routes, recommendations, and execution records |
| psycopg2-binary | PostgreSQL connections and parameterized SQL |
| PyArrow | Reads and batches Spark Parquet output for database loading |
| LangGraph | Defines the sequential Demand -> Anomaly -> Recommendation workflow and shared state |
| LangChain / LangSmith | Not used directly by the implemented application workflow; LangGraph is the orchestration dependency |
| python-dotenv | Loads `.env` configuration for host-side and containerized Python processes |
| FastAPI | Public station catalog, authentication, operational APIs, and health endpoints |
| Streamlit | Public map/station directory and role-aware operations dashboard |
| Docker / Docker Compose | Runs PostgreSQL, Kafka, the API, dashboard, worker, and optional Spark preprocessing |
| pytest | Focused tests for mapping, timestamps, route planning, agents, and coordinator configuration |

There is no standalone LangChain chain, tool, prompt chain, or LLM integration in the application code.

---

## 3. Repository Structure

Selected files and directories:

```text
BikeFlow/
├── agents/
│   ├── demand/
│   │   ├── agent.py
│   │   └── worker.py
│   ├── anomaly/
│   │   ├── agent.py
│   │   └── worker.py
│   ├── recommendation/
│   │   ├── agent.py
│   │   └── worker.py
│   └── __init__.py
├── coordinator/
│   ├── agent_execution.py
│   ├── graph.py
│   ├── state.py
│   ├── submit.py
│   └── worker.py
├── kafka/
│   ├── topics.py
│   ├── events.py
│   └── read_events.py
├── database/
│   ├── connection.py
│   ├── repository.py
│   ├── schema.sql
│   ├── migrations.sql
│   ├── seed_demo_data.py
│   └── recommendation_schema_check.sql
├── ingestion/
│   ├── preprocess.py
│   ├── download_data.py
│   ├── validate_data.py
│   └── validate_processed.py
├── api/
│   ├── main.py
│   ├── route_planner.py
│   └── routers/
├── dashboard/
│   ├── app.py
│   └── pages/
├── utils/
│   └── station_mapping.py
├── docs/
│   ├── FULL_PROJECT_AUDIT.md
│   └── FINAL_DASHBOARD_AND_WORKFLOW_VERIFICATION.md
├── tests/
│   ├── test_realtime_api_client.py
│   ├── test_route_planner.py
│   ├── test_station_mapping.py
│   └── ...
├── data/
│   ├── raw/
│   ├── extracted/
│   └── processed/
├── .streamlit/
│   └── config.toml
├── .env.example
├── Dockerfile
├── Dockerfile.agent
├── Dockerfile.api
├── Dockerfile.dashboard
├── compose.yaml
├── requirements.txt
├── requirements-agent.txt
├── requirements-services.txt
├── requirements-dashboard.txt
└── requirements-docker.txt
```

### Important modules

| Path | Responsibility |
|---|---|
| [ingestion/preprocess.py](ingestion/preprocess.py) | Extracts ZIP files, cleans trips, builds events/hourly metrics/stations, and writes Parquet |
| [database/repository.py](database/repository.py) | Loads station and hourly metric Parquet datasets into PostgreSQL |
| [database/schema.sql](database/schema.sql) | Creates the implementation's six data tables, foreign keys, constraints, and indexes |
| [agents/demand/agent.py](agents/demand/agent.py) | Calculates the historical-only station weekday/hour baselines |
| [agents/anomaly/agent.py](agents/anomaly/agent.py) | Scores pickup/return deviations and inserts anomalies |
| [agents/recommendation/agent.py](agents/recommendation/agent.py) | Finds and ranks nearby surplus/deficit station pairs |
| [coordinator/graph.py](coordinator/graph.py) | Defines the LangGraph StateGraph |
| [coordinator/worker.py](coordinator/worker.py) | Consumes Kafka pipeline requests and invokes LangGraph |
| [coordinator/submit.py](coordinator/submit.py) | Publishes a pipeline request to Kafka |
| [kafka/events.py](kafka/events.py) | Publishes stage and pipeline event messages |
| [kafka/read_events.py](kafka/read_events.py) | Reads workflow events for manual inspection |
| [api/routers/station_catalog.py](api/routers/station_catalog.py) | Batches, filters, and maps the current GBFS station feed |
| [api/routers/agent_executions.py](api/routers/agent_executions.py) | Queues and reports role-protected agent executions |
| [api/route_planner.py](api/route_planner.py) | Builds capacity-checked routes from approved recommendations |
| [dashboard/app.py](dashboard/app.py) | Role-aware public, manager, and driver navigation |
| [utils/station_mapping.py](utils/station_mapping.py) | Conservatively matches live GBFS and historical station IDs |

---

## 4. System Architecture and Workflow

### Architecture

```mermaid
flowchart LR
    CSV["Historical Citi Bike CSVs"] --> SPARK["PySpark preprocessing"]
    ZIP["Raw ZIP archives"] --> SPARK
    SPARK --> PARQUET["Trips, events, stations, hourly Parquet"]
    PARQUET --> LOADER["Database repository loader"]
    LOADER --> PG["PostgreSQL"]

    SUBMIT["pipeline.requested producer"] --> REQ["Kafka pipeline requests"]
    REQ --> WORKER["Kafka workflow worker"]
    WORKER --> GRAPH["LangGraph StateGraph"]

    GRAPH --> DEMAND["Demand Agent"]
    DEMAND --> ANOMALY["Anomaly Agent"]
    ANOMALY --> RECOMMEND["Recommendation Agent"]

    DEMAND <--> PG
    ANOMALY <--> PG
    RECOMMEND <--> PG
    WORKER --> EVENTS["Kafka agent-events topic"]
    EVENTS --> MONITOR["Event reader / operator"]

    GBFS["Citi Bike GBFS"] --> API["FastAPI"]
    API --> DASH["Streamlit dashboard"]
    DASH --> API
    API --> EXEC["agent_executions table"]
    API --> REQ
```

Public station requests use the GBFS feed through the API. Manager/admin operations and driver route views use authenticated API endpoints. Dashboard agent requests are persisted as `agent_executions`, dispatched through Kafka, and claimed by the coordinator worker. Historical station metrics and live station availability remain separate data sources.

### Execution sequence

```mermaid
sequenceDiagram
    participant Producer as Pipeline Submitter
    participant Kafka as Kafka Request Topic
    participant Worker as Workflow Worker
    participant Graph as LangGraph
    participant PG as PostgreSQL
    participant Demand as Demand Agent
    participant Anomaly as Anomaly Agent
    participant Recommend as Recommendation Agent
    participant Events as Kafka Event Topic

    Producer->>Kafka: pipeline.requested JSON
    Worker->>Kafka: Poll and consume request
    Worker->>Graph: Invoke with pipeline ID/state
    Graph->>Demand: Run Demand node
    Demand->>PG: Update baselines and agent_run
    Graph->>Events: demand agent.completed
    Graph->>Anomaly: Run Anomaly node
    Anomaly->>PG: Insert anomalies and update agent_run
    Graph->>Events: anomaly agent.completed
    Graph->>Recommend: Run Recommendation node
    Recommend->>PG: Insert pending recommendations
    Graph->>Events: recommendation agent.completed
    Graph->>Events: pipeline.completed
    Worker->>Kafka: Commit request offset after success
```

The preprocessing path is executed once or when source data is rebuilt. Agents execute sequentially within one LangGraph pipeline: Demand completes before Anomaly; Anomaly completes before Recommendation. Kafka decouples request submission from this database-backed workflow execution.

### Workflow steps

1. Download or provide one or more historical Citi Bike ZIP archives.
2. The Spark preprocessing script extracts CSV files and validates required fields.
3. Spark removes invalid and duplicate trips, filters implausible durations, and validates coordinates.
4. Spark writes cleaned trips, pickup/return events, station records, and hourly station metrics as Parquet.
5. The database repository loads stations and hourly metrics into PostgreSQL.
6. The Demand Agent creates previous-observation weekday/hour baselines.
7. The Anomaly Agent compares eligible observations with those baselines.
8. The Recommendation Agent finds anomaly-backed source/target candidates and ranks feasible pairs.
9. LangGraph passes shared state through those nodes.
10. Kafka carries pipeline requests and best-effort lifecycle events.
11. PostgreSQL remains the durable source of rows and execution history.

---

## 5. Agent Documentation

### 5.1 Demand Analysis Agent

- Implementation: [agents/demand/agent.py](agents/demand/agent.py)
- Standalone entry point: [agents/demand/worker.py](agents/demand/worker.py)
- LangGraph entry point: [coordinator/agent_execution.py](coordinator/agent_execution.py)

The agent reads `station_hourly_metrics` and updates:

- `expected_pickups`
- `expected_returns`
- `forecast_method`

For station `s`, weekday `d`, and New York local hour `h`:

```text
expected_pickups(t) = average(previous pickup_count values)
                       for s, d, h, with time < t

expected_returns(t) = average(previous return_count values)
                      for s, d, h, with time < t
```

The SQL partitions by:

- `station_id`
- New York local day of week
- New York local hour

It sorts by `bucket_start` and `metric_id`, with a window ending at one preceding row. The current observation and future observations are excluded. A minimum of three previous observations is required.

The forecast method is:

```text
weekday_hour_historical_mean_min3
```

Records with fewer than three previous comparable observations retain `NULL` expected values and `NULL` forecast method. This is normal for early observations and sparse station/hour combinations.

Standalone and LangGraph workers create a `demand` row in `agent_runs`, set it to `running`, commit that row, execute the calculation, and then mark it `completed` or `failed`. The completed worker stores input range, processed baseline count, and result JSON.

### 5.2 Anomaly Detection Agent

- Implementation: [agents/anomaly/agent.py](agents/anomaly/agent.py)
- Standalone entry point: [agents/anomaly/worker.py](agents/anomaly/worker.py)

The agent evaluates only metrics whose `forecast_method` equals `weekday_hour_historical_mean_min3` and which have non-NULL pickup and return baselines.

#### Formula

For each pickup or return dimension:

```text
absolute_difference = abs(observed - expected)

anomaly_score =
    abs(observed - expected)
    / greatest(abs(observed), abs(expected), 1)
```

The score is symmetric and nominally ranges from 0 to 1. It requires both:

- `absolute_difference >= 3.0`
- `anomaly_score >= 0.25`

Default severity thresholds are:

| Score range | Severity |
|---|---|
| 0.40 to less than 0.60 | medium |
| 0.60 to less than 0.80 | high |
| 0.80 and above | critical |
| At least the minimum thresholds but below 0.40 | low |

An observation where pickup or return differs from its baseline produces one of:

- `pickup_spike`
- `pickup_drop`
- `return_spike`
- `return_drop`

The agent inserts one row per qualifying metric/dimension into `station_anomalies`, including observed, expected, score, severity, description, and JSON evidence. `detected_at` uses PostgreSQL's current timestamp. The anomaly evidence stores the UTC bucket, New York local bucket, thresholds, and forecast method.

The agent requires a non-NULL caller `agent_run_id`. It updates the corresponding row in `agent_runs` as `completed` or `failed`. Repeated runs insert new anomaly history; they do not create a current-anomaly-only table.

### 5.3 Recommendation Agent

- Implementation: [agents/recommendation/agent.py](agents/recommendation/agent.py)
- Standalone entry point: [agents/recommendation/worker.py](agents/recommendation/worker.py)

The recommendation agent:

1. Requires at least one completed Anomaly Agent run.
2. Uses the latest completed anomaly run.
3. Finds the latest station-hour snapshot that contains at least 10 stations with both baselines.
4. Falls back to a snapshot containing at least two eligible stations for smaller datasets.
5. Calculates historical actual net flow and historical expected net flow:

```text
actual net_flow = return_count - pickup_count
expected net_flow = expected_returns - expected_pickups
flow_deviation = actual net_flow - expected net_flow
```

A station is a source candidate when:

- `flow_deviation >= 2.0`
- It has at least one anomaly signal from `return_spike` or `pickup_drop`
- The anomaly is medium, high, or critical

A station is a target candidate when:

- `flow_deviation <= -2.0`
- It has at least one anomaly signal from `pickup_spike` or `return_drop`
- The anomaly is medium, high, or critical

The geographic distance is calculated with the Haversine formula and an Earth radius of 6371.0088 km. Pairs farther than 2.0 km are excluded. The source and target must be different stations.

The transferable quantity is the minimum of the source surplus and target deficit. The suggested count is:

```text
floor(min(actual surplus, absolute deficit))
limited to 10 bikes
```

Pairs are excluded below 2 bikes.

Pair score:

```text
pressure_component = min(transferable / 10, 1)
severity_component =
    (source severity weight + target severity weight) / 8
proximity_component = max(0, 1 - distance_km / 2)

priority_score =
    35 * pressure_component +
    40 * severity_component +
    25 * proximity_component
```

The severity weights are low = 1, medium = 2, high = 3, and critical = 4. Priority bands are:

- Score 75 or more: `high`
- Score 50 to less than 75: `medium`
- Score below 50: `low`

Pairs are sorted by descending score, descending bike count, and ascending distance. One transfer is selected per source station and one per target station in the current snapshot. The maximum is 50 recommendations.

The agent checks for an existing row with the same source metric and target metric, even though the implementation comment calls this pending duplicate prevention. It is a pair-level check rather than a status-restricted pending-only check. New rows use status `pending`.

The recommendation is a historical redistribution suggestion, not confirmation of real-time bicycle inventory. The source station's `available_bikes` field is the calculated historical net-flow pressure, not an actual station snapshot.

---

## 6. LangGraph and Kafka Integration

### LangGraph

The shared [coordinator/state.py](coordinator/state.py) state is a `TypedDict` containing:

- `pipeline_id`
- `requested_at`
- `demand_result`
- `anomaly_result`
- `recommendation_result`
- `pipeline_status`
- `pipeline_error`

The graph compiled in [coordinator/graph.py](coordinator/graph.py) is:

```mermaid
flowchart LR
    START --> Demand[demand]
    Demand --> Anomaly[anomaly]
    Anomaly --> Recommendation[recommendation]
    Recommendation --> Complete[complete]
    Complete --> END
```

Each node calls [coordinator/agent_execution.py](coordinator/agent_execution.py), which opens a PostgreSQL connection, inserts a running `agent_runs` row, runs the agent, commits completed state, and updates `failed` state on exceptions.

Individual agent execution IDs are:

- Added to each node result as `agent_run_id`.
- Stored under `demand_result`, `anomaly_result`, and `recommendation_result` in LangGraph state.
- Summarized by the `complete` node as `demand_run_id`, `anomaly_run_id`, and `recommendation_run_id`.
- Published in pipeline and stage events.

There is no conditional graph branch or retry graph. An exception leaves execution in the worker's failure path rather than continuing to later nodes. LangGraph is used instead of a monolithic script because it makes state, node responsibilities, execution order, and stage events explicit.

### Apache Kafka

The request and event configuration is defined in [coordinator/worker.py](coordinator/worker.py) and [kafka/events.py](kafka/events.py).

| Setting | Default | Compose container value |
|---|---|---|
| Request topic | `bikeflow.pipeline.requests` | `bikeflow.pipeline.requests` |
| Event topic | `bikeflow.agent.events` | `bikeflow.agent.events` |
| Consumer group | `bikeflow-langgraph-coordinator` | `bikeflow-langgraph-coordinator` |
| Host bootstrap | `localhost:29092` or `localhost:9092` depending on context | Kafka container uses `kafka:9092` |
| External listener | Docker host: `localhost:29092` | `29092:29092` |
| Internal listener | Container network: `kafka:9092` | `9092` |

The request producer uses:

- Idempotence enabled.
- Acks set to `all`.
- A 15-second message timeout.
- Pipeline ID as the Kafka key.

An example request:

```json
{
  "event_type": "pipeline.requested",
  "pipeline_id": "unique-uuid",
  "requested_at": "2026-12-04T12:00:00+00:00",
  "workflow": "demand_anomaly_recommendation"
}
```

The worker:

- Auto-resets to earliest uncommitted message.
- Uses manual synchronous offset commits.
- Disables auto commit.
- Creates a pipeline ID if one is absent.
- Executes the graph for a valid `pipeline.requested` message.
- Commits after successful graph completion.
- Commits failed requests after publishing `pipeline.failed`, to avoid endless replay.
- Ignores unsupported event types after committing their offsets.

Pipeline events include:

- `agent.completed` for Demand, Anomaly, and Recommendation.
- `pipeline.completed`.
- `pipeline.failed`.
- `agent_execution.completed` and `agent_execution.failed` for dashboard-triggered work.

The separate request topic carries `agent_execution.requested` messages.

Event publication is best-effort. PostgreSQL `agent_runs` rows remain authoritative; event delivery failure is logged and does not replace committed database stage outcomes.

Kafka provides asynchronous decoupling and event transport. LangGraph provides workflow state and execution control. These responsibilities are separate.

The authenticated agent-execution API records queued/running/completed/failed status in `agent_executions`, then publishes a request to Kafka. The worker claims queued records idempotently and supports individual demand, anomaly, and recommendation stages or the complete workflow. Manager/admin access is required. Do not trigger a real execution casually: agents write results to PostgreSQL.

---

## 7. PostgreSQL Database Design

```mermaid
erDiagram
    STATIONS ||--o{ STATION_HOURLY_METRICS : has
    STATIONS ||--o{ STATION_ANOMALIES : has
    STATION_HOURLY_METRICS ||--o{ STATION_ANOMALIES : explains
    AGENT_RUNS ||--o{ STATION_ANOMALIES : tracks
    STATIONS ||--o{ RECOMMENDATIONS : source
    STATIONS ||--o{ RECOMMENDATIONS : target
    STATION_HOURLY_METRICS ||--o{ RECOMMENDATIONS : source_metric
    STATION_HOURLY_METRICS ||--o{ RECOMMENDATIONS : target_metric
    AGENT_RUNS ||--o{ RECOMMENDATIONS : tracks
    USERS ||--o{ AGENT_EXECUTIONS : requests
    TRUCKS ||--o{ TRUCK_ROUTES : assigned
    TRUCK_ROUTES ||--o{ ROUTE_STOPS : contains
```

### Tables

| Table | Purpose | Key / relationships |
|---|---|---|
| `stations` | Station identity and coordinates | `station_id TEXT PRIMARY KEY` |
| `station_hourly_metrics` | Observed and forecast station-hour activity | Identity `metric_id`; FK `station_id`; unique `(station_id, bucket_start)` |
| `station_anomalies` | One anomaly row per unusual metric/dimension | Identity `anomaly_id`; FKs to station, metric, and agent run |
| `recommendations` | Pending or resolved redistribution suggestions | Identity `recommendation_id`; source/target station FKs and metric FKs |
| `agent_runs` | Demand, anomaly, and recommendation lifecycle records | UUID primary key |
| `processing_runs` | Spark or other processing component lifecycle records | UUID primary key |
| `users`, `roles` | Authentication identities and role assignments | `users.role_id` references `roles` |
| `trucks`, `drivers` | Vehicle capacity and driver assignment | Driver profile links a user and optional truck |
| `truck_routes`, `route_stops`, `route_execution_logs` | Generated routes and driver execution | Route stops reference historical stations |
| `agent_executions` | Dashboard-triggered asynchronous agent work | UUID primary key; partial unique index prevents concurrent execution of the same type |
| `realtime_metrics` | Optional persisted station snapshots | Schema exists; no periodic snapshot writer is currently deployed |

### `stations`

- `station_id`: text identifier, because source station IDs are not guaranteed to be numeric.
- `station_name`, `latitude`, `longitude`.
- `created_at`, `updated_at` as timezone-aware timestamps.

### `station_hourly_metrics`

- `metric_id`: identity primary key.
- `station_id`: foreign key to `stations`.
- `bucket_start`: `TIMESTAMPTZ`.
- `pickup_count`, `return_count`, `net_flow`.
- `net_flow = return_count - pickup_count`.
- `expected_pickups`, `expected_returns`.
- `forecast_method`.

The unique constraint prevents duplicate station/hour rows.

### `station_anomalies`

Stores `anomaly_type`, observed and expected values, normalized score, severity, description, JSON evidence, metric, station, and agent run. Severity is constrained to `low`, `medium`, `high`, or `critical`.

Indexes cover station/time and severity.

### `recommendations`

Stores source/target stations and metrics, priority score and priority, bike count, explanation, evidence, status, and agent run. Priority is constrained to low/medium/high/critical and status to pending/accepted/rejected/completed. A check prevents identical source and target stations.

Indexes cover priority/score and creation time.

### `agent_runs`

Tracks `demand`, `anomaly`, or `recommendation` with:

- Running lifecycle status
- Input window
- Records processed
- Result JSON
- Error text
- Start and completion timestamps

Allowed statuses are `pending`, `running`, `completed`, and `failed`.

### `processing_runs`

Tracks component, status, processed record count, timestamps, and errors for preprocessing jobs.

### Connection configuration

[database/connection.py](database/connection.py) reads:

- `POSTGRES_HOST`
- `POSTGRES_PORT`
- `POSTGRES_DB`
- `POSTGRES_USER`
- `POSTGRES_PASSWORD`

The host-side default is `127.0.0.1:5433`. Docker Compose overrides the worker with `postgres:5432`.

---

## 8. Data Pipeline and Dataset

### Source data

The repository example dataset is August 2026 Citi Bike trip data stored as `data/raw/2026-08-citibike-tripdata.zip`. The script extracts CSVs into `data/extracted/` and writes processed datasets into `data/processed/`.

Source fields include trip ID, start/end timestamps, station IDs/names, coordinates, and rider category.

### Spark transformations

[ingestion/preprocess.py](ingestion/preprocess.py) performs:

- ZIP extraction.
- Explicit absolute CSV discovery.
- Header and schema inference.
- Selection of required columns.
- Naive timestamp parsing.
- Null and duplicate-trip removal.
- Duration validation from greater than zero through 24 hours.
- Coordinate validation.
- Clean trip Parquet output.
- Pickup/return event union.
- Hourly station aggregation.
- Station extraction and deduplication.

Outputs:

- `data/processed/trips`
- `data/processed/events`
- `data/processed/hourly_metrics`
- `data/processed/stations`

### Hourly metrics schema

The Parquet hourly dataset contains:

- `station_id`
- `bucket_start`
- `pickup_count`
- `return_count`
- `net_flow`

PostgreSQL additionally stores:

- `expected_pickups`
- `expected_returns`
- `forecast_method`

### Zero-activity hours

The current Spark preprocessing implementation emits only station-hour rows produced by pickup or return events. It does not generate missing zero-activity station-hours.

The live database currently contains the expected 1,749,869 station-hour records, so a SQL backfill was applied or the database was otherwise populated to complete station-specific ranges. This README does not describe that backfill as part of [ingestion/preprocess.py](ingestion/preprocess.py): future preprocessing rebuilds need to generate zero hours in the pipeline or include an equivalent repeatable load/backfill step. The station range is bounded by each station's first and last observed event and does not prove continuous station availability for the entire range.

### Timezone handling

Original Citi Bike timestamps are New York local wall-clock values without timezone suffixes.

Spark explicitly configures:

```python
.config("spark.sql.session.timeZone", "America/New_York")
```

It also sets `SPARK_LOCAL_IP=127.0.0.1`, `spark.driver.host=127.0.0.1`, and `spark.driver.bindAddress=0.0.0.0`.

The database stores `TIMESTAMPTZ` values as UTC-backed PostgreSQL instants. [database/repository.py](database/repository.py) attaches `America/New_York` to naive Parquet timestamps before insertion:

```python
bucket_start = row["bucket_start"].replace(tzinfo=NY_TIMEZONE)
```

Before a reload, verify existing timestamp values rather than reapplying the correction twice.

---

## 9. Docker and Containerization

### Dockerfile

[Dockerfile](Dockerfile) is the Spark/preprocessing image:

- Python 3.11 slim Debian base.
- Java 17 headless JRE.
- Java home and PATH configuration.
- Dependencies from `requirements-docker.txt`.
- Spark and PySpark workload.
- Default command runs `ingestion/preprocess.py`.

### Dockerfile.agent

[Dockerfile.agent](Dockerfile.agent) is the agent/workflow image:

- Python 3.11 slim Debian base.
- Dependencies from `requirements-agent.txt`.
- Copies agents, database, coordinator, Kafka, and tests.
- Default command runs `coordinator.worker`.

It includes LangGraph, psycopg2-binary, python-dotenv, and confluent-kafka.

### Compose services

| Service | Role |
|---|---|
| `postgres` | PostgreSQL 16, host port 5433 to container port 5432, persistent named volume |
| `kafka` | Apache Kafka 4.4.0 broker/controller, external host port 29092, internal port 9092 |
| `spark-preprocess` | Profile `preprocess`; builds Spark image and mounts the repository at `/app` |
| `agents-worker` | Runs the long-lived Kafka/LangGraph coordinator worker |
| `api-server` | FastAPI on host port 8080 |
| `dashboard` | Streamlit on host port 8501; enabled with the `dashboard` profile |

PostgreSQL uses the external Docker volume:

```text
bikeflow_postgres_data
```

Do not remove it during normal shutdown.

The API and worker wait for healthy PostgreSQL and Kafka containers. The dashboard waits for the healthy API. PostgreSQL health uses `pg_isready`; Kafka health lists topics through the broker's internal listener. Existing Compose orphan containers are not automatically removed by the commands below.

### Compose versus one-off execution

```powershell
docker compose --profile dashboard up -d
```

Starts infrastructure, API, worker, and dashboard. Add `--profile preprocess` when running the optional Spark preprocessing service.

```powershell
docker compose run --rm spark-preprocess
```

Runs a one-off preprocessing container and removes it afterward. Agent executions should normally be submitted through the authenticated API/dashboard so the execution status is tracked.

---

## 10. Environment Variables and Setup

### Variables used by the code

| Variable | Purpose | Host-side example |
|---|---|---|
| `POSTGRES_HOST` | PostgreSQL host | `127.0.0.1` |
| `POSTGRES_PORT` | PostgreSQL host port | `5433` |
| `POSTGRES_DB` | Database name | `bikeflow` |
| `POSTGRES_USER` | Database user | `postgres` |
| `POSTGRES_PASSWORD` | Database password | Set locally; never commit |
| `KAFKA_BOOTSTRAP_SERVERS` | Kafka broker address | `localhost:29092` on host |
| `KAFKA_REQUEST_TOPIC` | Pipeline request topic | `bikeflow.pipeline.requests` |
| `KAFKA_EVENT_TOPIC` | Lifecycle event topic | `bikeflow.agent.events` |
| `KAFKA_COORDINATOR_GROUP` | Worker consumer group | `bikeflow-langgraph-coordinator` |
| `APP_ENV` | Application environment label | `development` |
| `LOG_LEVEL` | Python worker log level | `INFO` |
| `JWT_SECRET` | Signs authentication tokens | Set a unique secret; replace the example value |
| `JWT_EXPIRATION_HOURS` | Token lifetime | `24` |
| `API_BASE_URL` | Dashboard-to-API URL | Compose sets `http://api-server:8080` |

Compose sets host/container differences itself:

- Host PostgreSQL: `127.0.0.1:5433`.
- Worker PostgreSQL: `postgres:5432`.
- Host Kafka: `localhost:29092`.
- Worker Kafka: `kafka:9092`.

Use [.env.example](.env.example) as a template. Replace `POSTGRES_PASSWORD` and `JWT_SECRET` with local values before starting services. The template JWT key is not suitable for deployment. Never commit a real `.env`.

### Windows PowerShell setup

```powershell
git clone https://github.com/jevin-sutariya/BikeFlow.git
cd BikeFlow

Copy-Item .env.example .env
notepad .env
```

Configure the real `.env` for host-side use:

```env
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
POSTGRES_DB=bikeflow
POSTGRES_USER=postgres
POSTGRES_PASSWORD=<set-local-password>
KAFKA_BOOTSTRAP_SERVERS=localhost:29092
KAFKA_REQUEST_TOPIC=bikeflow.pipeline.requests
KAFKA_EVENT_TOPIC=bikeflow.agent.events
KAFKA_COORDINATOR_GROUP=bikeflow-langgraph-coordinator
APP_ENV=development
LOG_LEVEL=INFO
```

The example `.env` also contains the JWT and dashboard settings. Keep secrets local.

Create the external PostgreSQL volume required by Compose, then build and start the application:

```powershell
docker volume create bikeflow_postgres_data
docker compose build api-server dashboard agents-worker
docker compose --profile dashboard up -d
docker compose ps
```

Open the dashboard at `http://localhost:8501` and the API documentation at `http://localhost:8080/docs`. Public map/station views do not require a login. Manager and driver views require database-backed accounts.

For a new, empty database only, apply the schema and phase migrations in order:

```powershell
Get-Content database/schema.sql |
  docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

Get-Content database/migrations.sql |
  docker compose exec -T postgres sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
```

Do not use the bootstrap instructions to reset a populated database. Inspect the migration and current schema first. The Compose PostgreSQL volume is persistent; do not remove it during normal shutdown.

The optional `database.seed_demo_data` script creates development-only demo accounts and trucks with fixed passwords. Use it only in a local demo environment; do not expose those accounts or use them in production.

Run preprocessing only when the historical dataset needs to be loaded or rebuilt:

```powershell
docker compose run --rm spark-preprocess
```

Load processed Parquet data host-side:

```powershell
python -m database.repository
```

---

## 11. Issues Encountered and Solutions

### Spark invalid Windows hostname/network

**Symptom:** Spark reported an invalid Spark URL or could not bind its driver under Windows networking.

**Root cause:** The Spark driver advertised or resolved through a Windows host name instead of an explicit loopback address.

**Solution:** Set `SPARK_LOCAL_IP=127.0.0.1` and configure `spark.driver.host=127.0.0.1` plus `spark.driver.bindAddress=0.0.0.0`.

**Verification:**

```powershell
docker compose run --rm spark-preprocess
```

The preprocessing command should reach `All preprocessing completed successfully.` without a Spark URL binding error.

### Spark used the wrong timezone

**Symptom:** Spark/bucket timestamps did not match New York wall-clock times.

**Root cause:** The session inherited an unrelated machine timezone.

**Solution:** Explicitly set `spark.sql.session.timeZone=America/New_York`.

**Verification:**

```sql
SELECT
    MIN(bucket_start),
    MAX(bucket_start),
    MIN(bucket_start AT TIME ZONE 'America/New_York'),
    MAX(bucket_start AT TIME ZONE 'America/New_York')
FROM station_hourly_metrics;
```

### Naive Parquet timestamps became UTC wall-clock values

**Symptom:** PostgreSQL values appeared several hours offset from New York source times.

**Root cause:** The timezone-naive Parquet datetime was interpreted in PostgreSQL's UTC session timezone.

**Solution:** Attach `America/New_York` to each naive Parquet datetime before inserting it. Existing records must be corrected once with explicit timezone conversion rather than repeatedly applying the correction.

**Verification:**

```sql
SELECT bucket_start,
       bucket_start AT TIME ZONE 'America/New_York' AS local_time
FROM station_hourly_metrics
ORDER BY bucket_start
LIMIT 10;
```

### Missing zero-activity station-hours

**Symptom:** The original hourly aggregation omitted station-hours with no pickup or return event.

**Root cause:** Aggregation emitted only observed event combinations.

**Solution/status:** A station-specific SQL backfill can generate missing hours between each station's first and last event and insert zero pickup/return/net-flow rows. The live database was verified with 1,749,869 metric rows. However, [ingestion/preprocess.py](ingestion/preprocess.py) still does not generate those rows automatically.

**Verification:**

```sql
SELECT COUNT(*), COUNT(*) FILTER (WHERE pickup_count = 0 AND return_count = 0)
FROM station_hourly_metrics;
```

### Future data leakage in demand baselines

**Symptom:** The earlier leave-one-out baseline could include observations later than the target observation.

**Root cause:** The window was not strictly past-only.

**Solution:** Use a window of all preceding rows only:

```sql
ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
```

**Verification:** For a baseline record, confirm it uses only earlier matching weekday/hour observations by reviewing the demand agent implementation and rerunning demand calculation from a controlled dataset.

### Insufficient demand baseline samples

**Symptom:** Many expected-demand fields are `NULL`.

**Root cause:** A station/weekday/local-hour partition has fewer than three previous observations.

**Solution:** This is expected behavior, not a SQL failure. Use at least three observations or improve station-hour coverage.

**Verification:**

```sql
SELECT
    COUNT(*) AS total,
    COUNT(expected_pickups) AS pickup_baselines,
    COUNT(*) FILTER (WHERE expected_pickups IS NULL) AS missing_baselines
FROM station_hourly_metrics;
```

### Anomaly SQL percent formatting

**Symptom:** Psycopg2 reported SQL interpolation or operator errors in anomaly description formatting.

**Root cause:** Psycopg2 interpreted `%` as a Python-style query parameter marker.

**Solution:** Escape a literal percent sign in the SQL text as `%%`.

**Verification:** Run the Anomaly Agent and confirm it returns `anomalies_detected` and writes rows rather than failing during SQL execution.

### Docker image did not reflect source edits

**Symptom:** Rebuilt containers continued to execute old Python code.

**Root cause:** Docker reused an earlier image layer rather than copying updated source files.

**Solution:**

```powershell
docker compose build --no-cache agents-worker
docker compose up -d --force-recreate agents-worker
```

A normal image rebuild after source changes is:

```powershell
docker compose build
docker compose up -d --force-recreate
```

### Recommendation agent undefined counter

**Symptom:** Recommendation execution failed or could not report skipped existing records.

**Root cause:** `skipped_existing_pending` was referenced without an initialized counter.

**Solution:** Initialize `skipped_existing_pair = 0` and increment it when the source/target metric pair already exists.

**Verification:**

```sql
SELECT result_summary->>'recommendations_skipped_existing_pending'
FROM agent_runs
WHERE agent_name = 'recommendation'
ORDER BY started_at DESC
LIMIT 1;
```

---

## 12. Execution Commands and Examples

### Start the application

```powershell
docker compose --profile dashboard up -d
docker compose ps
```

The dashboard is available at `http://localhost:8501`; FastAPI documentation is at `http://localhost:8080/docs`. Public station endpoints do not require authentication. Operational endpoints require an authorized role.

### Check the public station catalog

```powershell
Invoke-RestMethod "http://localhost:8080/api/v1/stations/map?limit=10"
```

The response is paginated. Missing live values remain unavailable; historical trip metrics are never substituted.

### Submit an agent execution

Obtain a JWT by logging in with a provisioned account at `/api/v1/auth/login`. Manager/admin users can submit an individual stage or the complete workflow. This operation writes execution results to PostgreSQL; do not use it as a harmless connectivity check.

```powershell
$body = @{ execution_type = "workflow" } | ConvertTo-Json
Invoke-RestMethod `
  -Method Post `
  -Uri "http://localhost:8080/api/v1/agent-executions/" `
  -Headers @{ Authorization = "Bearer <JWT>" } `
  -ContentType "application/json" `
  -Body $body
```

Supported `execution_type` values are `demand`, `anomaly`, `recommendation`, and `workflow`. Check execution history at `/api/v1/agent-executions/` using the same authorization header.

### Run demand agent

Host virtual environment:

```powershell
.\.venv\Scripts\Activate.ps1
python -m agents.demand.worker
```

Inside Compose:

```powershell
docker compose run --rm agents-worker python -m agents.demand.worker
```

### Run anomaly agent

```powershell
python -m agents.anomaly.worker
```

Or:

```powershell
docker compose run --rm agents-worker python -m agents.anomaly.worker
```

### Run recommendation agent

```powershell
python -m agents.recommendation.worker
```

Or:

```powershell
docker compose run --rm agents-worker python -m agents.recommendation.worker
```

### Start Kafka/LangGraph worker

```powershell
docker compose up -d agents-worker
docker compose logs -f agents-worker
```

### Submit full pipeline

Host-side:

```powershell
python -m coordinator.submit --pipeline-id demo-001
```

Inside Compose:

```powershell
docker compose run --rm agents-worker python -m coordinator.submit --pipeline-id demo-001
```

### Monitor Kafka events

Host-side:

```powershell
python -m kafka.read_events --timeout 60 --from-beginning
```

Inside Compose:

```powershell
docker compose run --rm agents-worker python -m kafka.read_events --timeout 60 --from-beginning
```

### View workflow logs

```powershell
docker compose logs -f agents-worker
docker compose logs --tail=200 agents-worker
docker compose ps
```

### Verify agent runs

```sql
SELECT
    agent_name,
    status,
    records_processed,
    result_summary,
    started_at,
    completed_at,
    error_message
FROM agent_runs
ORDER BY started_at DESC;
```

### Count anomalies

```sql
SELECT severity, COUNT(*)
FROM station_anomalies
GROUP BY severity
ORDER BY severity;

SELECT anomaly_type, COUNT(*)
FROM station_anomalies
GROUP BY anomaly_type
ORDER BY anomaly_type;
```

### Count recommendations

```sql
SELECT priority, status, COUNT(*)
FROM recommendations
GROUP BY priority, status
ORDER BY priority, status;
```

### Inspect failures

```sql
SELECT
    agent_name,
    agent_run_id,
    error_message,
    started_at,
    completed_at
FROM agent_runs
WHERE status = 'failed'
ORDER BY started_at DESC;
```

### Stop containers safely

```powershell
docker compose stop
```

To remove containers while preserving the named PostgreSQL volume:

```powershell
docker compose down
```

Do not use `docker compose down -v` as a normal shutdown command.

---

## 13. Current Implementation Status

The following status was verified on December 9, 2026. Database counts are point-in-time evidence and may change after agent executions.

| Area | Status | Notes |
|---|---|---|
| Historical data pipeline and agents | Implemented | Spark preprocessing, PostgreSQL persistence, demand baselines, anomaly detection, and recommendations |
| LangGraph and Kafka | Implemented | Request/event topics; worker runs individual stages or the complete workflow |
| Public station experience | Implemented | Live GBFS map and paginated station directory, separate from historical metrics |
| API and authentication | Implemented | Public station endpoints; role-protected operational endpoints |
| Operations and driver dashboard | Implemented | Overview, anomalies, recommendations, routes, agent execution, service health, and driver route views |
| Route generation | Implemented; not exercised in this verification | Requires accepted recommendations, an active truck, and a manager-selected starting station |
| Real-time snapshot persistence | Not implemented | `realtime_metrics` exists, but no periodic GBFS snapshot writer is running |
| Kafka retry/dead-letter queue | Not implemented | Failed request messages are logged and committed to prevent endless replay |
| Zero-activity-hour preprocessing | Partially implemented | Historical database contains backfilled rows; Spark preprocessing does not generate all missing station-hours itself |

### Point-in-time database and feed evidence

The read-only inventory found 2,474 historical stations, 1,749,869 hourly metrics, 582,208 anomaly rows, 50 pending recommendations, and 17 agent runs. At verification there were 0 routes, 0 `agent_executions`, and 0 persisted realtime snapshots. The public GBFS endpoint returned 2,520 stations, displayed in pages of 250.

The GBFS-to-history mapping uses a unique normalized-name match and coordinates within 25 m. At the observed feed snapshot, 2,450 IDs mapped uniquely, 2 were ambiguous, and 22 had no match; uncertain stations remain unmapped.

---

## 14. Testing and Validation

Run the focused station, route-planner, and coordinator regression tests from the repository root:

```powershell
python -m pytest tests/test_realtime_api_client.py tests/test_station_mapping.py tests/test_route_planner.py tests/test_coordinator_config.py -q
```

These tests cover invalid GBFS timestamp fallback, conservative station matching, route-planning constraints, and coordinator configuration. The verified command completed with 8 passing tests.

This focused suite is not a full integration test. Docker startup, public API behavior, anonymous 401 responses, Kafka topic/consumer status, and desktop rendering were checked separately. See [docs/FINAL_DASHBOARD_AND_WORKFLOW_VERIFICATION.md](docs/FINAL_DASHBOARD_AND_WORKFLOW_VERIFICATION.md) for the evidence and limitations.

### SQL validation

```sql
-- Core table counts
SELECT
    (SELECT COUNT(*) FROM stations) AS stations,
    (SELECT COUNT(*) FROM station_hourly_metrics) AS metrics,
    (SELECT COUNT(*) FROM station_anomalies) AS anomalies,
    (SELECT COUNT(*) FROM recommendations) AS recommendations,
    (SELECT COUNT(*) FROM agent_runs) AS agent_runs,
    (SELECT COUNT(*) FROM agent_executions) AS agent_executions,
    (SELECT COUNT(*) FROM truck_routes) AS routes,
    (SELECT COUNT(*) FROM realtime_metrics) AS realtime_snapshots;

-- Recent completed executions
SELECT agent_name, status, records_processed, started_at, completed_at
FROM agent_runs
ORDER BY started_at DESC
LIMIT 10;

-- Demand coverage
SELECT
    COUNT(*) AS total,
    COUNT(expected_pickups) AS pickup_baselines,
    COUNT(expected_returns) AS return_baselines
FROM station_hourly_metrics;

-- Anomaly evidence
SELECT anomaly_type, severity, COUNT(*)
FROM station_anomalies
GROUP BY anomaly_type, severity
ORDER BY anomaly_type, severity;

-- Recommendation evidence
SELECT priority, status, COUNT(*), AVG(priority_score)
FROM recommendations
GROUP BY priority, status
ORDER BY priority;
```

### Docker and API health

```powershell
docker compose ps
docker compose logs --tail=100 postgres kafka api-server dashboard agents-worker
Invoke-RestMethod http://localhost:8080/health
Invoke-WebRequest -UseBasicParsing http://localhost:8501/_stcore/health
```

### Kafka event validation

```powershell
python -m kafka.read_events --timeout 30 --from-beginning
```

Successful pipeline execution should show `agent.completed` events for each stage and `pipeline.completed`. Failures should show `pipeline.failed` and a corresponding failed `agent_runs` row where an agent stage failed.

---

## 15. Architecture Decisions and Limitations

### Decisions

- PostgreSQL is used instead of MongoDB because the course design and the implemented schema need relational station, metric, anomaly, recommendation, and run relationships.
- Spark performs repeatable historical preprocessing and Parquet conversion.
- The Demand Agent is historical-only to avoid future-observation leakage.
- Three deterministic agents provide modular responsibilities without requiring an LLM.
- LangGraph provides explicit workflow state and node sequencing.
- Kafka provides asynchronous pipeline requests and telemetry decoupling.
- Public GBFS availability is kept distinct from historical demand metrics.
- Dashboard-triggered executions have their own persisted lifecycle in `agent_executions`.
- Docker provides reproducible infrastructure and service networking.

### Limitations

- GBFS is fetched for public station views, but no periodic realtime inventory snapshots are persisted.
- Some GBFS stations report unavailable or invalid station-level timestamps; the API uses the feed timestamp fallback and keeps unavailable counts as `N/A`.
- Ambiguous and unmatched historical/GBFS station IDs remain unmapped.
- Recommendation quantities are heuristic transfer suggestions.
- Route generation is a straight-line heuristic, not road routing or an optimal vehicle-routing solver; the return leg is not included in the estimate.
- Missing-hour records must be repeatably addressed during preprocessing or by an explicit backfill.
- Anomaly thresholds are practical defaults requiring operational evaluation.
- Repeated anomaly runs can create cumulative anomaly history.
- Manager/driver dashboard workflows require provisioned accounts; the optional demo seed script contains fixed development passwords and must not be used in production.
- Kafka event delivery is best-effort; PostgreSQL remains authoritative.
- The implementation does not claim exactly-once Kafka delivery or distributed transactions.
- It has no Kafka retry/DLQ implementation.

---

## 16. Git and Branch Information

Branch names depend on the checkout. Use `git branch --show-current` to see the active branch.

### Common commands

```powershell
git status
git branch --show-current
git pull --ff-only
git log --oneline --decorate --graph --all -15
```

Create a commit:

```powershell
git add README.md
git diff --cached
git commit -m "Update BikeFlow project documentation"
git push
```

Do not stage `.env`, raw data, extracted CSV files, processed Parquet data, virtual environments, or cache directories. Commit only source and documentation changes.
