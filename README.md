# BikeFlow - Distributed AI-Based Bike-Sharing Management System

**Course:** Distributed Systems Design (DSD)  
**Current branch:** `features/agent-implementation`  
**Documentation status:** December 4, 2026

> **Project status (8 December 2026):** The repository contains the PostgreSQL schema, three data-analysis agents, a LangGraph workflow coordinator, and Kafka request/event integration. End-to-end execution against the current Docker services still needs to be verified in the target environment.
BikeFlow processes historical NYC Citi Bike trip data, calculates station-level demand baselines, identifies abnormal activity, and generates deterministic bicycle redistribution recommendations. The Demand, Anomaly, and Recommendation agents are coordinated by LangGraph, with Kafka carrying pipeline requests and lifecycle events and PostgreSQL storing results.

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

The current implementation includes a historical batch-processing pipeline, a read-only FastAPI service, and a Streamlit dashboard that reads results through the API. Kafka-based event replay and coordinated AI agents are later development stages; they should not be described as completed until implemented and tested.
---

## 1. Project Overview

### Problem statement

Bike-sharing operators must balance bicycle availability across stations. Historical trip records reveal recurring station-hour demand patterns, but unusual pickup or return activity can create temporary surpluses and deficits. BikeFlow provides a reproducible, distributed analysis pipeline for identifying such patterns and proposing redistribution actions.

The current system operates on historical Citi Bike data. It does not consume a live Citi Bike API and does not confirm real-time bicycle inventory.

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

### Stakeholders and capabilities

The primary stakeholders are course evaluators, operators reviewing redistribution suggestions, developers, and analysts. The implemented system can:

- Show station-level historical pickup and return counts.
- Estimate expected station demand from earlier comparable observations.
- Flag statistically unusual station-hours.
- Suggest a limited number of pending redistribution actions.
- Record and inspect agent failures and successful executions.
- Publish workflow progress as Kafka events.

### Why a distributed multi-agent design

The agents have separate responsibilities and data lifecycles:

- Demand analysis creates baselines.
- Anomaly detection depends on those baselines.
- Recommendation generation consumes both baselines and anomaly signals.

LangGraph executes these dependent stages in order and carries their results as pipeline state. Kafka accepts pipeline requests and reports lifecycle events; PostgreSQL remains the source of persisted agent results.

---

## 2. Technology Stack

| Technology | Role in BikeFlow |
|---|---|
| Python 3.11 | Agent logic, Spark entry points, database access, Kafka integration, and LangGraph workflow |
| Apache Spark 4.3 / PySpark | Extracts and cleans trip CSV data, creates events and station-hour aggregates, and writes Parquet |
| Apache Kafka 4.4.0 | Carries pipeline requests and workflow/agent event messages |
| kafka-python | Python Kafka producer, consumer, and topic management implementation |
| PostgreSQL 16 | Stores stations, hourly metrics, anomalies, recommendations, processing runs, and agent runs |
| psycopg2-binary | PostgreSQL connections and parameterized SQL |
| PyArrow | Reads and batches Spark Parquet output for database loading |
| LangGraph | Defines the sequential Demand -> Anomaly -> Recommendation workflow and shared state |
| LangChain / LangSmith | Not used directly by the implemented application workflow; LangGraph is the orchestration dependency |
| python-dotenv | Loads `.env` configuration for host-side and containerized Python processes |
| Docker / Docker Compose | Runs PostgreSQL, Kafka, Spark preprocessing, and the workflow worker |
| Streamlit | Dependency and [dashboard/app.py](dashboard/app.py) placeholder are present, but no Streamlit application is implemented |
| FastAPI | Dependency is present in the local environment lock file, but [api/main.py](api/main.py) is empty |
| pytest | Test framework; focused tests cover graph sequencing and agent calculations, but there is no end-to-end integration suite |

There is no standalone LangChain chain, tool, prompt chain, or LLM integration in the application code.

---

## 3. Repository Structure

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
├── kafka_integration/
│   ├── __init__.py
│   ├── agent_publisher.py
│   ├── consumer.py
│   ├── events.py
│   ├── producer.py
│   ├── read_events.py
│   └── topics.py
├── database/
│   ├── connection.py
│   ├── repository.py
│   ├── schema.sql
│   └── recommendation_schema_check.sql
├── ingestion/
│   ├── preprocess.py
│   ├── download_data.py
│   ├── validate_data.py
│   └── validate_processed.py
├── api/
│   └── main.py              # Empty
├── dashboard/
│   └── app.py               # Empty
├── docs/
│   ├── architecture.md
│   └── demo_plan.md
├── tests/
│   └── test_recommendation.py
├── data/
│   ├── raw/
│   ├── extracted/
│   └── processed/
├── .env.example
├── Dockerfile
├── Dockerfile.agent
├── compose.yaml
├── requirements.txt
├── requirements-agent.txt
└── requirements-docker.txt
```

### Important modules

| Path | Responsibility |
|---|---|
| [ingestion/preprocess.py](ingestion/preprocess.py) | Extracts ZIP files, cleans trips, builds events/hourly metrics/stations, and writes Parquet |
| [database/repository.py](database/repository.py) | Loads station and hourly metric Parquet datasets into PostgreSQL |
| [database/schema.sql](database/schema.sql) | Creates the application tables, foreign keys, constraints, and indexes |
| [agents/demand/agent.py](agents/demand/agent.py) | Calculates the historical-only station weekday/hour baselines |
| [agents/anomaly/agent.py](agents/anomaly/agent.py) | Scores pickup/return deviations and inserts anomalies |
| [agents/recommendation/agent.py](agents/recommendation/agent.py) | Finds and ranks nearby surplus/deficit station pairs |
| [coordinator/graph.py](coordinator/graph.py) | Defines the LangGraph StateGraph |
| [coordinator/worker.py](coordinator/worker.py) | Consumes Kafka pipeline requests and invokes LangGraph |
| [coordinator/submit.py](coordinator/submit.py) | Publishes a pipeline request to Kafka |
| [kafka_integration/topics.py](kafka_integration/topics.py) | Defines and creates Kafka topics |
| [kafka_integration/producer.py](kafka_integration/producer.py) | Publishes Kafka messages |
| [kafka_integration/consumer.py](kafka_integration/consumer.py) | Consumes messages and manages offsets |
| [kafka_integration/events.py](kafka_integration/events.py) | Creates pipeline requests and lifecycle events |
| [kafka_integration/agent_publisher.py](kafka_integration/agent_publisher.py) | Publishes stage and pipeline event messages |
| [kafka_integration/read_events.py](kafka_integration/read_events.py) | Reads workflow events for manual inspection |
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
```

[api/main.py](api/main.py) and [dashboard/app.py](dashboard/app.py) are empty placeholders. They are not currently part of an implemented runtime data flow.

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

The agent groups observations by:

- `station_id`
- New York local day of week
- New York local hour

It sorts by `bucket_start` and uses only preceding observations. The current observation and future observations are excluded. By default, a minimum of three previous observations is required.

The forecast method is:

```text
historical_mean
```

Records with fewer than three previous comparable observations retain `NULL` expected values and `NULL` forecast method. This is normal for early observations and sparse station/hour combinations.

Standalone and LangGraph workers create a `demand` row in `agent_runs`, set it to `running`, commit that row, execute the calculation, and then mark it `completed` or `failed`. The completed worker stores input range, processed baseline count, and result JSON.

### 5.2 Anomaly Detection Agent

- Implementation: [agents/anomaly/agent.py](agents/anomaly/agent.py)
- Standalone entry point: [agents/anomaly/worker.py](agents/anomaly/worker.py)

The agent evaluates metrics with the configured demand `forecast_method` (by default `historical_mean`) and non-NULL pickup and return baselines.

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

The agent inserts one row per qualifying metric/dimension into `station_anomalies`, including observed, expected, score, severity, description, and JSON evidence. Lifecycle state is stored separately in `anomaly_lifecycles`.

The agent requires a non-NULL caller `agent_run_id`. It updates the corresponding row in `agent_runs` as `completed` or `failed`. Repeated runs insert new anomaly history; they do not create a current-anomaly-only table.

### 5.3 Recommendation Agent

- Implementation: [agents/recommendation/agent.py](agents/recommendation/agent.py)
- Standalone entry point: [agents/recommendation/worker.py](agents/recommendation/worker.py)

The recommendation agent:

1. Requires at least one completed Anomaly Agent run.
2. Uses this pipeline's completed anomaly run, or the latest completed run for a standalone invocation.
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

The shared [coordinator/state.py](coordinator/state.py) `TypedDict` carries the
pipeline ID, request time, each agent result, pipeline status, and failure
details. The compiled graph in [coordinator/graph.py](coordinator/graph.py)
coordinates the agents in dependency order:

```mermaid
flowchart LR
    START --> Demand[demand]
    Demand -->|success| Anomaly[anomaly]
    Demand -->|failure| Failed[failure]
    Anomaly -->|success| Recommendation[recommendation]
    Anomaly -->|failure| Failed
    Recommendation -->|success| Complete[complete]
    Recommendation -->|failure| Failed
    Complete --> END
    Failed --> END
```

Each agent node calls
[coordinator/agent_execution.py](coordinator/agent_execution.py), which records
the run in `agent_runs`, persists its summary and pipeline context, and records
failed runs before returning an error to the graph. The Recommendation agent
receives the Anomaly run ID created by the same pipeline instead of selecting
an unrelated globally latest run.

The pipeline ID is a non-empty correlation string; standalone agents do not
require one. Successful run summaries include the pipeline ID and, for
Recommendation, the upstream anomaly run ID. Failure summaries preserve the
same context. The graph publishes pipeline and per-agent lifecycle events through the
provided Kafka event publisher. Agent-stage failures take the explicit
`failure` route and publish `agent.failed` and `pipeline.failed`; successful
execution publishes `pipeline.completed`. Event publication is best-effort so
a reporting failure does not interrupt the database-backed agent work.
The recommendation agent supports `priority_weighted`, `nearest_surplus`, and
the opt-in `auto` strategy. Live status and nearby alternatives remain unsupported.

### Optional availability-based algorithm selection

Defaults remain unchanged. Set these environment variables to opt in:

```text
DEMAND_FORECASTING_ALGORITHM=auto
ANOMALY_ALGORITHM=dynamic
RECOMMENDATION_STRATEGY=auto
```

- Demand uses only earlier observations of the same station, weekday and hour:
  historical mean with at least the configured minimum samples, rolling average
  from seven comparable observations, and EWMA from 21 (with the default
  seven-observation rolling window). `forecast_method` is recorded as `auto`;
  the run summary reports the selected algorithms.
- Anomaly detection uses at most 52 prior comparable observations: MAD with at
  least 20 and nonzero MAD, otherwise z-score with at least 10 and nonzero
  variance, otherwise relative deviation. Run summaries count selections and
  anomaly evidence identifies the selected algorithm.
- Recommendation uses priority-weighted ranking when qualifying anomaly
  signals exist on both sides. Otherwise it selects nearest feasible historical
  flow pairs and labels them lower-confidence. These are historical estimates,
  **not** verified live bicycle or dock availability.

These are deterministic data-availability rules, not accuracy guarantees or
majority votes. Automatic forecasting does not select the seasonal method.

The Kafka worker commits each processed request after graph execution. The
workflow does not currently have durable LangGraph checkpointing, automatic
stage retries, or a dead-letter topic; those would require additional
idempotency and recovery design.

### Apache Kafka

Apache Kafka provides asynchronous communication between pipeline request submission, workflow execution, and agent lifecycle event reporting. The integration uses `kafka-python` for message production, consumption, topic management, and event publishing.

#### Kafka Configuration

| Setting | Value |
|---|---|
| Request topic | `bikeflow.pipeline.requests` |
| Event topic | `bikeflow.agent.events` |
| Coordinator consumer group | `bikeflow-langgraph-coordinator` |
| Host bootstrap server | `127.0.0.1:29092` |
| Internal bootstrap server | `kafka:9092` |
| Number of partitions | 3 |
| Replication factor | 1 |
| Broker mode | KRaft |
| Persistent volume | `bikeflow_kafka_workflow_data` |
| Serialization format | JSON |
| Python Kafka client | `kafka-python==3.0.13` |
| Coordinator maximum polling interval | 3600000 ms (60 minutes) |

#### Kafka Integration Modules

The `kafka_integration/` package provides reusable components for Kafka communication.

| Module | Responsibility |
|---|---|
| [topics.py](kafka_integration/topics.py) | Defines and creates Kafka topics |
| [producer.py](kafka_integration/producer.py) | Publishes JSON messages with delivery confirmation |
| [consumer.py](kafka_integration/consumer.py) | Consumes messages and manages manual offset commits |
| [events.py](kafka_integration/events.py) | Creates standardized pipeline requests and lifecycle events |
| [agent_publisher.py](kafka_integration/agent_publisher.py) | Publishes agent events and handles publication failures |
| [read_events.py](kafka_integration/read_events.py) | Reads and displays agent and pipeline lifecycle events |
| [__init__.py](kafka_integration/__init__.py) | Defines the Kafka integration package |

#### Producer and Consumer

The producer implements:

- JSON message serialization and key-based partition assignment.
- Idempotence enabled and acknowledgements set to `all`.
- Delivery confirmation and publication error handling.
- Topic, partition, and offset reporting.

The consumer implements:

- Consumer group-based consumption and automatic partition assignment.
- Manual synchronous offset commits with automatic offset commits disabled.
- Configurable maximum polling interval for long-running workflows.
- JSON deserialization, error handling, and graceful shutdown.
- Consumer recovery and automatic partition rebalancing.

#### Pipeline Requests and Lifecycle Events

An example pipeline request:

```json
{
  "event_type": "pipeline.requested",
  "pipeline_id": "unique-uuid",
  "requested_at": "2026-12-08T12:00:00+00:00",
  "workflow": "demand_anomaly_recommendation"
}
```

Published lifecycle event types include:

- `agent.completed` for Demand, Anomaly, and Recommendation.
- `pipeline.completed`.
- `pipeline.failed`.

The reusable event publisher includes unique event identifiers, schema versions, UTC timestamps, pipeline identifiers, and agent result summaries.

The coordinator uses [coordinator/submit.py](coordinator/submit.py) and [coordinator/worker.py](coordinator/worker.py) together with the reusable `kafka_integration/` package to submit pipeline requests, invoke LangGraph, publish lifecycle events, and commit request offsets after processing.

Event publication remains best-effort. PostgreSQL remains the authoritative source of persisted agent results.

#### Distributed System Features

| Feature | Implementation |
|---|---|
| Asynchronous communication | Decouples producers and consumers through Kafka topics |
| Horizontal scalability | Distributes partitions across consumers within a consumer group |
| Workload distribution | Distributes messages across multiple partitions |
| Consumer recovery | Resumes consumption from previously committed offsets |
| Automatic rebalancing | Reassigns partitions when consumers join or leave |
| Message persistence | Configures persistent Docker storage for messages and offsets |
| Message ordering | Maintains ordering within individual partitions |
| Producer reliability | Uses idempotence, acknowledgements, and delivery confirmation |

#### Kafka Testing and Validation

Initial standalone testing was performed using Apache Kafka 4.0.0, Docker, and Python 3.11. Runtime verification of the consolidated `kafka-python` implementation is pending.

The standalone test topics are `bikeflow.demand`, `bikeflow.anomaly`, and `bikeflow.recommendation`. Pipeline requests and lifecycle events were also tested using synthetic messages.

| Test | Verified result |
|---|---|
| Topic creation | Three partitions per test topic |
| Producer and consumer communication | JSON messages successfully published and consumed |
| Pipeline request and event publishing | Synthetic requests and lifecycle events successfully delivered |
| Manual offset commits | Committed offsets verified |
| Horizontal scalability | Three consumers assigned six partitions, two per consumer |
| Workload distribution | 30 messages processed across three consumers: 11, 8, and 11 |
| Consumer recovery | Three pending messages recovered after consumer restart |
| Automatic rebalancing | Six partitions reassigned across two remaining consumers: four and two |
| Consumer lag | Zero after all messages were processed |

#### Current Integration Status

The reusable Kafka integration package is implemented using `kafka-python`. The unified Docker Compose configuration includes Apache Kafka 4.4.0, internal and external listeners, persistent Kafka storage, and automatic topic initialization before coordinator startup.

The coordinator uses the reusable Kafka integration package to submit pipeline requests, consume messages, execute the LangGraph workflow, and publish lifecycle events. Runtime verification of the migrated implementation and end-to-end testing with PostgreSQL, LangGraph, and the actual agents remain pending.

The single-broker configuration demonstrates consumer recovery, workload distribution, and automatic rebalancing, but does not provide broker-level fault tolerance. Exactly-once workflow execution, automatic retries, and dead-letter queues are not implemented.

Kafka provides asynchronous message transport, while LangGraph provides workflow state and execution control.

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
```

### Tables

| Table | Purpose | Key / relationships |
|---|---|---|
| Python | Data pipeline, database loader, agent services | In use |
| Apache Spark / PySpark | Clean and transform historical CSV data | Preprocessing completed for current dataset |
| Parquet | Store cleaned trips, events, hourly metrics, and stations | Generated |
| Docker / Docker Compose | Run Spark preprocessing and PostgreSQL | In use |
| PostgreSQL 16 | Store station records, hourly metrics, and future agent results | Container and `bikeflow` database confirmed; loader connection fix pending |
| Kafka | Distribute replayed station events between services | Planned / not yet confirmed implemented |
| LangGraph | Coordinate the agent workflow | Planned / not yet confirmed implemented |
| FastAPI | Read-only station and hourly-metric endpoints backed by PostgreSQL | Implemented and verified |
| Streamlit | Dashboard with date/station filters and hourly activity chart | Implemented; database currently empty |
| `stations` | Station identity and coordinates | `station_id TEXT PRIMARY KEY` |
| `station_hourly_metrics` | Observed and forecast station-hour activity | Identity `metric_id`; FK `station_id`; unique `(station_id, bucket_start)` |
| `station_anomalies` | One anomaly row per unusual metric/dimension | Identity `anomaly_id`; FKs to station, metric, and agent run |
| `recommendations` | Pending or resolved redistribution suggestions | Identity `recommendation_id`; source/target station FKs and metric FKs |
| `agent_runs` | Demand, anomaly, and recommendation lifecycle records | UUID primary key |
| `processing_runs` | Spark or other processing component lifecycle records | UUID primary key |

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
- Copies agents, database, coordinator, kafka_integration, and tests.
- Default command runs `coordinator.worker`.

It includes LangGraph, psycopg2-binary, python-dotenv, and kafka-python.

### Compose services

| Service | Role |
|---|---|
| `postgres` | PostgreSQL 16, host port 5433 to container port 5432, persistent named volume |
| `kafka` | Apache Kafka 4.4.0 broker/controller, external host port 29092, internal port 9092 |
| `db-migrate` | Applies the workflow migration before dependent services start |
| `spark-preprocess` | Profile `preprocess`; builds Spark image and mounts the repository at `/app` |
| `agents-worker` | Builds agent image and runs the long-lived Kafka/LangGraph worker |
| `agent-db-check` | Profile `tools`; checks the agent's database connection |
| `api-server` | FastAPI service, host port 8080 |
| `dashboard` | Profile `dashboard`; Streamlit service, host port 8501 |

PostgreSQL uses the external Docker volume:

```text
bikeflow_postgres_data
```

Do not remove it during normal shutdown.

Kafka uses the named volume `bikeflow_kafka_data` by default. To preserve data
from an existing Kafka container's anonymous volume, find its volume name with
`docker inspect bikeflow-kafka`, set `KAFKA_DATA_VOLUME` to that name in `.env`,
and stop the old broker before starting its replacement. Do not mount the same
Kafka data volume in two running brokers.

The worker waits for healthy PostgreSQL and Kafka containers and a successful
database migration. PostgreSQL health uses `pg_isready`. Kafka health lists
topics through the broker's internal listener.
### 6.1 Python virtual environment

The workflow worker initializes the required Kafka topics before starting the coordinator. The maximum consumer polling interval is configured to 60 minutes to support long-running agent workflows.

### Compose versus one-off execution

```powershell
docker compose up -d
```

Starts services normally. It is appropriate for the long-running `agents-worker` and infrastructure services.

```powershell
docker compose run --rm spark-preprocess
docker compose run --rm agents-worker python -m agents.demand.worker
```

Runs a one-off service container and removes it afterward. Compose service overrides replace the default command.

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

Compose sets host/container differences itself:

- Host PostgreSQL: `127.0.0.1:5433`.
- Worker PostgreSQL: `postgres:5432`.
- Host Kafka: `localhost:29092`.
- Worker Kafka: `kafka:9092`.

Use [.env.example](.env.example) as a template. Never commit a real `.env`.

### Windows PowerShell setup

```powershell
git clone https://github.com/jevin-sutariya/BikeFlow.git
cd BikeFlow
git switch features/agent-implementation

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
KAFKA_BOOTSTRAP_SERVERS=127.0.0.1:29092
KAFKA_REQUEST_TOPIC=bikeflow.pipeline.requests
KAFKA_EVENT_TOPIC=bikeflow.agent.events
KAFKA_COORDINATOR_GROUP=bikeflow-langgraph-coordinator
KAFKA_MAX_POLL_INTERVAL_MS=300000
APP_ENV=development
LOG_LEVEL=INFO
```

Create a host virtual environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

The repository has separate full and container dependency files. Use `requirements-agent.txt` for agent-container dependencies and `requirements-docker.txt` for the Spark image.

### Docker setup

```powershell
docker volume create bikeflow_postgres_data
docker volume create bikeflow_kafka_data
docker compose build
docker compose up -d postgres kafka
docker compose ps
```

If reusing an existing Kafka data volume, set `KAFKA_DATA_VOLUME` to its name
instead of creating `bikeflow_kafka_data`.

The schema is initialized automatically only when PostgreSQL's data volume is
new. The `db-migrate` service applies the workflow migration to existing
databases when the worker or API starts; it requires the original base schema.
Run `docker compose run --rm db-migrate` to apply it independently.
Database
integration tests require a disposable, empty database specified with
`BIKEFLOW_TEST_DATABASE_DSN`; they create tables and test data in that database.
For an `agent_execution.requested` event, the worker claims an existing queued
`agent_executions` row and records the final result or failure there.

Run preprocessing:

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

### Start infrastructure

```powershell
docker compose up -d postgres kafka
docker compose ps
docker compose logs --tail=100 postgres kafka
```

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
python -m kafka_integration.read_events --timeout 60 --from-beginning
```

Inside Compose:

```powershell
docker compose run --rm agents-worker python -m kafka_integration.read_events --timeout 60 --from-beginning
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

### 6.10 Run the minimal read-only API

From the BikeFlow project root, start PostgreSQL and the API as separate containers in the same Compose project:

```powershell
docker compose up --build -d api-server
```

Open the interactive API documentation at `http://localhost:8080/docs`. Try:

- `GET /health` to check that the API process is responding.
- `GET /stations?limit=10` to ask the API for up to ten stations from PostgreSQL.

The API container connects to the database using the Compose service hostname `postgres` and container port `5432`. It exposes `GET /stations`, `GET /metrics/date-range`, and `GET /metrics?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&station_id=...`. An empty `items` list means the query succeeded but no matching rows were found. The API uses the `postgres` database account for simplicity; a dedicated restricted read-only database role is a later hardening step.

### 6.11 Run the Streamlit dashboard

Start PostgreSQL, the API, and the dashboard as separate containers in one Compose project:

```powershell
docker compose --profile dashboard up --build -d dashboard
```

Open `http://localhost:8501`. The dashboard fetches available stations and date bounds from FastAPI, then calls the API for hourly metrics matching the selected date range and optional station. Inside the Compose network, it calls `http://api-server:8000`; it does not connect directly to PostgreSQL. The dashboard displays totals, an hourly pickups/returns chart, and the matching metric rows. The API caps each metrics response at 10,000 rows, so narrow the date range or select one station for larger datasets.

The API is also published on host port `8080` for local testing and Swagger at `http://localhost:8080/docs`. PostgreSQL is published on host port `5433` for optional host-side database tools.

### 6.12 Stop containers safely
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

### 6.10 Test agent-container database connectivity

From the BikeFlow project root, run the one-shot connectivity check:

```powershell
docker compose --profile tools run --build --rm agent-db-check
```

The agent connects to the PostgreSQL service at `postgres:5432` (not `localhost:5433`, which is for connections from the Windows host). Compose waits for database health and the migration.

The one-shot check prints the connected database/server and reads the row count from `public.stations`. A count of zero means the query succeeded but station data has not been loaded yet. The `--rm` option removes the check container when it exits; PostgreSQL remains running. Set `POSTGRES_PASSWORD` consistently; changing the Compose value does not update a role in an already-initialized database volume.

### 6.11 Stop containers safely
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

The live database was checked on December 4, 2026. Counts are point-in-time evidence and can change with further runs.

| Status | Feature | Evidence |
|---|---|---|
| Completed | Historical CSV/Spark preprocessing | Parquet trips, events, hourly metrics, and stations |
| Completed | PostgreSQL schema | Six implementation tables and indexes |
| Completed | Explicit New York Spark timezone | `preprocess.py` session configuration |
| Completed | Naive Parquet timestamp attachment | `database/repository.py` uses `America/New_York` |
| Completed | Station-hour backfill in live database | 1,749,869 metric rows verified |
| Completed | Demand Agent | 544,642 baseline records in the latest recorded run |
| Completed | Anomaly Agent | 145,552 anomalies in a recorded execution |
| Completed | Recommendation Agent | 50 pending recommendations verified |
| Completed | LangGraph sequential graph | Demand -> Anomaly -> Recommendation -> complete |
| Completed | Kafka request worker | Kafka request and event integration |
| Completed | Kafka event reader | Temporary unique inspector consumer group |
| Completed | Agent run tracking | Demand, anomaly, and recommendation lifecycle rows |
| Partially implemented | Missing-hour preprocessing | Backfill exists in database state, but Spark output does not generate zero-hour rows |
| Partially implemented | Dashboard | Directory/file placeholder is present; no UI |
| Partially implemented | API | Directory/file placeholder is present; no routes |
| Partially implemented | Automated tests | Focused recommendation and coordinator tests; no end-to-end integration suite |
| Partially implemented | Kafka failure handling | Worker commits failed requests and publishes failure events, but has no retry/DLQ system |
| Planned | Live station inventory | Not present in source data |
| Planned | Real-time Citi Bike ingestion | Not implemented |
| Planned | Recommendation acceptance/completion workflow | Status values exist, but UI/process automation does not |
| Planned | Monitoring and operational dashboards | Not implemented |

### Implementation-status table

| Feature | Completed | Partially Implemented | Planned |
|---|---:|---:|---:|
| Data preprocessing | Yes |  |  |
| PostgreSQL persistence | Yes |  |  |
| Demand Agent | Yes |  |  |
| Anomaly Agent | Yes |  |  |
| Recommendation Agent | Yes |  |  |
| LangGraph workflow | Yes |  |  |
| Kafka integration | Yes |  |  |
| Zero-hour generation |  | Yes |  |
| API |  |  | Yes |
| Dashboard |  |  | Yes |
| Automated tests |  | Yes |  |
| Live inventory |  |  | Yes |
| Retry/DLQ |  |  | Yes |

### Recorded execution examples

These are historical run evidence, not guaranteed live totals:

| Item | Recorded/latest evidence |
|---|---:|
| Stations | 2,474 |
| Complete station-hour metrics | 1,749,869 |
| Demand baselines | 544,642 |
| Anomaly run eligible metrics | 544,642 |
| Anomalies in a recorded run | 145,552 |
| Recorded recommendation run | 50 |
| Recommendation priority distribution | 5 high and 45 medium |

Live checks may show a larger cumulative anomaly count because repeated anomaly runs insert more historical rows. Live recommendation count was 50 pending rows at verification.
| Download August 2026 Citi Bike archive | Done | Archive is in `data/raw/` |
| Extract the six CSV files | Done | Files are in `data/extracted/` |
| Run Spark preprocessing in Docker | Done | Linux-based Docker run avoided the earlier Windows Hadoop native-library issue |
| Generate cleaned trips Parquet | Done | `data/processed/trips/` exists |
| Generate pickup/return events Parquet | Done | `data/processed/events/` exists |
| Generate hourly station metrics Parquet | Done | `data/processed/hourly_metrics/` exists |
| Generate station reference Parquet | Done | `data/processed/stations/` exists |
| Start PostgreSQL 16 Docker container | Done | Container name: `bikeflow-postgres` |
| Confirm `bikeflow` database inside Docker | Done | Verified with `psql` inside the container |
| Resolve Windows PostgreSQL 18 vs Docker PostgreSQL 16 port conflict | Verify | Change Docker host mapping to `5433:5432`; update `.env` to port `5433` |
| Apply/verify six application tables | Done | Defined in `database/schema.sql`; check with `\dt` |
| Connect Python repository to Docker PostgreSQL | Done | Previous attempt reached Windows PostgreSQL 18.6 on port 5432 |
| Load station rows | Done | Run `python -m database.repository` after connection succeeds |
| Load hourly metric rows | Done | Run `python -m database.repository` after connection succeeds |
| Record actual PostgreSQL row counts | Done | Use the SQL count query in Section 6.9 |
| Implement Kafka event replay / distributed messaging | Planned | Not yet confirmed implemented |
| Implement and orchestrate the three agents | Planned | Not yet confirmed implemented |
| Implement API and dashboard | Planned | Not yet confirmed implemented |

### Database row-count record

Fill in this table using the results of the all-table row-count query in Section 6.9 after the loader succeeds. No counts are entered here yet because they have not been verified.

| PostgreSQL table | Verified row count | Date checked |
|---|---:|---|
| `stations` | Not yet verified | — |
| `station_hourly_metrics` | Not yet verified | — |
| `agent_runs` | Not yet verified | — |
| `station_anomalies` | Not yet verified | — |
| `recommendations` | Not yet verified | — |
| `processing_runs` | Not yet verified | — |

## 10. Known issues and notes

- **Wrong PostgreSQL instance:** Windows has PostgreSQL 18.6 on port `5432`; Docker runs PostgreSQL 16. Use Docker host port `5433` and `.env` port `5433` for BikeFlow.
- **Persistent password:** Updating `POSTGRES_PASSWORD` in the Compose file does not reset an existing database role password when the named volume has already been initialized. Keep the actual role password and `.env` synchronized.
- **Windows Spark/Hadoop issue:** Earlier direct Windows Spark writes encountered Hadoop `NativeIO` / `winutils` problems. The project moved Spark preprocessing into Docker/Linux to avoid relying on Windows Hadoop native binaries.
- **ZIP vs CSV:** Extract the ZIP archive first. Spark must read the extracted `.csv` files, not the `.zip` file.
- **Spark output folders:** Parquet output paths are directories, not single `.parquet` files.
- **No confirmed inventory:** Historical trip data does not directly provide live station bike availability.
- **No destructive database reset:** Avoid `docker compose down -v` during normal development because it deletes the named database volume.

---

## 14. Testing and Validation

### Existing automated test

[tests/test_recommendation.py](tests/test_recommendation.py) contains pure unit tests for:

- Haversine distance from a point to itself.
- High/medium/low priority bands.
- Candidate classification for surplus and deficit stations.
- Selection of a nearby source/target pair and suggested bike count.

The following files currently contain no implemented test code:

- [tests/test_agents.py](tests/test_agents.py)
- [tests/test_database.py](tests/test_database.py)
- [tests/test_kafka.py](tests/test_kafka.py)

Run recommendation unit tests from the repository root:

```powershell
python -m unittest tests/test_recommendation.py
```

Or:

```powershell
python -m pytest tests/test_recommendation.py
```

Do not claim complete integration coverage. The existing test does not start Kafka, execute PostgreSQL, invoke LangGraph, or run Spark preprocessing.

### SQL validation

```sql
-- Core table counts
SELECT
    (SELECT COUNT(*) FROM stations) AS stations,
    (SELECT COUNT(*) FROM station_hourly_metrics) AS metrics,
    (SELECT COUNT(*) FROM station_anomalies) AS anomalies,
    (SELECT COUNT(*) FROM recommendations) AS recommendations,
    (SELECT COUNT(*) FROM agent_runs) AS agent_runs;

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

### Docker health

```powershell
docker compose ps
docker compose logs --tail=100 postgres kafka agents-worker
docker exec bikeflow-postgres pg_isready -U postgres -d bikeflow
```

### Kafka event validation

```powershell
python -m kafka_integration.read_events --timeout 30 --from-beginning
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
- Docker provides reproducible infrastructure and service networking.

### Limitations

- The dataset is historical, not live.
- No station inventory snapshot confirms currently available bikes.
- Recommendation quantities are heuristic transfer suggestions.
- Missing-hour records must be repeatably addressed during preprocessing or by an explicit backfill.
- Anomaly thresholds are practical defaults requiring operational evaluation.
- Repeated anomaly runs can create cumulative anomaly history.
- There is no duplicate recommendation status workflow in a UI.
- Kafka event delivery is best-effort; PostgreSQL remains authoritative.
- The implementation does not claim exactly-once Kafka delivery or distributed transactions.
- It has no Kafka retry/DLQ implementation.
- API and dashboard components are not implemented.
- Test coverage is limited to pure recommendation calculations.

---

## 16. Git and Branch Information

The current branch is:

```text
features/agent-implementation
```

This branch contains Demand, Anomaly, Recommendation, LangGraph, Kafka, Docker, and database agent implementation work.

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
git commit -m "Document BikeFlow agent implementation"
git push origin features/agent-implementation
```

Do not stage `.env`, raw data, extracted CSV files, processed Parquet data, virtual environments, or cache directories. Commit only source and documentation changes.
