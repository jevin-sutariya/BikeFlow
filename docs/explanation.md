## What BikeFlow Does

BikeFlow is a distributed system that analyzes historical NYC Citi Bike trip data and recommends bicycle redistribution between stations.

It does **not** use live bike inventory or a real-time Citi Bike API. Its recommendations are based on historical pickup/return patterns.

## Main Components

- **Spark preprocessing** — Cleans trip data and creates hourly station metrics.
- **PostgreSQL** — Stores stations, metrics, anomalies, recommendations, and execution history.
- **Demand agent** — Estimates normal pickup and return counts for each station/day/hour.
- **Anomaly agent** — Finds unusual increases or decreases compared with the baseline.
- **Recommendation agent** — Matches surplus stations with nearby deficit stations and ranks transfers.
- **LangGraph** — Runs the three agents in sequence.
- **Kafka** — Delivers workflow requests and publishes progress events.
- **FastAPI** — Provides station, metric, workflow, and recommendation endpoints.
- **Streamlit** — Displays historical activity and generated recommendations.

The main architecture is defined in `compose.yaml`.

## Data Flow

```text
Citi Bike CSV/ZIP
       ↓
PySpark preprocessing
       ↓
Trips, stations, pickup/return events, hourly metrics
       ↓
Load into PostgreSQL
       ↓
Dashboard/FastAPI submits workflow for a date
       ↓
Kafka request published
       ↓
LangGraph coordinator
       ↓
Demand Agent → Anomaly Agent → Recommendation Agent
       ↓
PostgreSQL stores every run and result
       ↓
FastAPI returns workflow status and recommendations
       ↓
Streamlit dashboard displays them
```

## Agent Flow

### 1. Demand Analysis

`Demand agent` calculates historical expected demand.

For example:

- Station A, Monday, 8 AM
- Uses previous observations for the same station, weekday, and hour
- Calculates expected pickups and expected returns
- Stores the result in `station_hourly_metrics`

The baselines help distinguish normal demand from unusual behavior.

The baseline is calculated from **past activity at the same station, for the same weekday, and at the same hour**.

Example:

```text
For station 519, Monday, 8:00–9:00 AM
Baseline = average of previous Monday 8 AM pickups and returns
```

The Demand Agent groups hourly data as:

```text
(station_id, weekday, hour)
```

For a metric at time `t`, it compares only observations occurring **before `t`**. It does not use future records or the target hour’s own observed value, preventing data leakage.

Conceptually:

```text
Expected pickups =
    Average(past pickup counts for the same station, weekday, and hour)

Expected returns =
    Average(past return counts for the same station, weekday, and hour)
```

For example:

```text
Previous Monday 8 AM: 12 pickups
Previous other Mondays: 10, 14, 11 pickups
Expected pickups = (12 + 10 + 14 + 11) / 4 = 11.75
```

The default forecasting method is **historical mean**.

Its data requirements are:

- **0–2 observations:** limited/no reliable baseline
- **3+ observations:** normal historical-mean baseline
- It also records whether the baseline used limited comparable history or a fallback.

The agent stores the following in `station_hourly_metrics`:

- `expected_pickups`
- `expected_returns`
- `forecast_method`
- `baseline_confidence`

The selected date in the dashboard controls the cutoff: baselines and anomalies for that date use only information available before that date.

### 2. Anomaly Detection

`Anomaly agent` compares observed values with those baselines.

Examples:

- Too many pickups → possible bike shortage
- Too many returns → possible bike surplus
- Much lower activity than expected → a drop anomaly

It assigns anomaly severity and tracks anomalies through lifecycle states such as new, active, escalated, and resolved.

### 3. Redistribution Recommendation

`Recommendation agent` identifies:

- **Source stations** — likely have excess bikes
- **Target stations** — likely need bikes
- **Nearby pairs** — uses geographic distance
- **Transfer quantity** — calculates a practical number of bikes
- **Priority** — low, medium, or high

It does not verify whether bikes are currently available.

## Workflow Orchestration

`LangGraph workflow` executes:

```text
START
  → Demand
  → Anomaly
  → Recommendation
  → Complete
```

If Demand, Anomaly, or Recommendation fails, the workflow enters a failure state instead of continuing to later stages.

The `coordinator worker`:

1. Reads requests from Kafka.
2. Claims the workflow execution in PostgreSQL.
3. Runs the LangGraph pipeline.
4. Records completion or failure.
5. Publishes lifecycle events.
6. Supports workflow retry after failures.

A database outbox in `coordinator/outbox.py` helps Kafka delivery survive temporary broker failures.

## API and Dashboard

The `FastAPI application` exposes endpoints such as:

- `GET /stations`
- `GET /metrics`
- `POST /workflows`
- `GET /workflows/{execution_id}`
- `POST /workflows/{execution_id}/retry`
- `GET /recommendations`

The `Streamlit dashboard` calls those endpoints. A user selects a date, submits a workflow, refreshes its status, and views the resulting recommendations.

## Database

The core `schema` contains:

- `stations`
- `station_hourly_metrics`
- `station_anomalies`
- `recommendations`
- `agent_runs`
- `anomaly_lifecycles`
- `agent_executions`

`agent_runs` and `agent_executions` provide tracing: each pipeline records which agents ran, how many records they processed, whether they succeeded, and their errors.

## Kafka

Kafka acts as the **message broker** between submitting a workflow and the worker that runs it.

```text
Dashboard → FastAPI → PostgreSQL outbox → Kafka request topic
                                         ↓
                              Coordinator worker runs agents
                                         ↓
                              Kafka event topic: progress/results
```

- When you submit a workflow, the API records it in PostgreSQL and queues a request in an **outbox**. The worker publishes that request to Kafka.
- The coordinator worker consumes it and runs **Demand → Anomaly → Recommendation**.
- As agents complete or fail, the worker publishes lifecycle events—such as `agent.completed` or `pipeline.failed`—to Kafka.
- PostgreSQL remains the durable store for results and status. The dashboard checks workflow status through the API, which reads PostgreSQL; it doesn’t need to consume Kafka directly.

In short: **Kafka carries messages; PostgreSQL stores the lasting records; the coordinator does the work.**

## Docker

Docker is how BikeFlow **packages and runs its parts as separate services**. Instead of installing and starting PostgreSQL, Kafka, the API, and the worker manually, Docker Compose starts the containers and connects them.

For example, `compose.yaml` defines containers for:

- PostgreSQL — stores data and workflow status
- Kafka — carries workflow messages and events
- Coordinator/agent worker — consumes requests and runs the agents
- FastAPI — serves the API
- Streamlit dashboard — optional user interface
- Spark preprocessing — a one-off job to prepare historical data

Compose puts them on an internal network, so services can reach each other by name—for example, the worker connects to `postgres` and `kafka`. It also starts services in dependency order and checks that PostgreSQL and Kafka are ready.

Some ports are exposed to your computer: the dashboard at `localhost:8501`, the API at `localhost:8080`, and Kafka at `localhost:29092`. Database and Kafka data use Docker volumes so they can persist when containers stop.

**Docker runs the components; it doesn’t run the agent logic itself.** LangGraph controls the Demand → Anomaly → Recommendation sequence, Kafka carries messages, and PostgreSQL stores the results.

## Important Simplification

This is primarily a **distributed historical analytics system**, not an AI/LLM system. The forecasting and recommendation logic is deterministic numerical/statistical logic, while LangGraph provides orchestration and Kafka/PostgreSQL provide the distributed infrastructure.