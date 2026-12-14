# BikeFlow Database Tables and Flows

This guide covers the tables defined in [`database/schema.sql`](../database/schema.sql)
and the workflow additions in
[`database/workflow_migration.sql`](../database/workflow_migration.sql).
PostgreSQL is the durable store; Kafka carries requests and events between
services.

## Tables at a glance

| Table | What it stores | Used by |
|---|---|---|
| `stations` | Station IDs, names, and coordinates. | Data loading; API/dashboard station lists; Recommendation Agent distance calculations. |
| `station_hourly_metrics` | Observed pickups, returns, and net flow for each station-hour, plus expected pickups/returns and baseline metadata. | Data loading; Demand Agent reads history and writes baselines; Anomaly Agent evaluates hourly observations; Recommendation Agent selects a snapshot. API/dashboard reads metrics. |
| `station_anomalies` | Individual detected anomaly observations, including observed/expected values, score, severity, evidence, and agent run. | Anomaly Agent writes; Recommendation Agent reads signals; execution history links them to `agent_runs`. |
| `anomaly_lifecycles` | Ongoing state for an anomaly pattern, such as consecutive occurrences, escalation, expiry, or resolution. Separate from individual anomaly observations. | Anomaly lifecycle manager creates and updates records across runs. |
| `recommendations` | Suggested source station, target station, transfer count, priority, explanation, evidence, and status. These are historical-data suggestions, not confirmed inventory. | Recommendation Agent writes; API/dashboard reads. |
| `agent_runs` | One Demand, Anomaly, or Recommendation agent execution: status, pipeline ID, input window, counts, result summary, and errors. | Coordinator/agent execution wrapper writes; API and other agents use run IDs to associate results and filter by pipeline. |
| `agent_executions` | A submitted standalone agent execution or complete workflow: target date, queue/running/completed/failed status, attempts, and result. | API creates and reports status; coordinator claims and updates it. |
| `workflow_request_outbox` | A workflow request waiting to be published to Kafka, plus delivery attempts and errors. | API inserts it with `agent_executions`; coordinator dispatches it to the Kafka request topic. |
| `recommendation_outbox` | A generated recommendation event waiting to be published to Kafka. | Agent execution code inserts it; coordinator dispatches it to the Kafka event topic. |
| `recommendation_run_items` | Join table associating a recommendation with the agent run that produced or reused it. | Agent execution code writes it; API uses it to return recommendations for a particular pipeline run. |
| `processing_runs` | Intended lifecycle record for Spark/data-processing jobs. | Table and index are defined in the schema; the current Python processing path does not appear to write to this table. |

1. understand
2. distributed concepts - 
3. who what
4. report

## Relationship diagram

Solid relationships below represent foreign keys. `recommendations` has separate
source and target relationships to `stations` and `station_hourly_metrics`.
`processing_runs` is currently independent.

```mermaid
erDiagram
    stations ||--o{ station_hourly_metrics : has
    stations ||--o{ station_anomalies : observed_at
    station_hourly_metrics ||--o{ station_anomalies : measured_by
    agent_runs ||--o{ station_anomalies : detected_in

    station_hourly_metrics ||--o{ anomaly_lifecycles : tracks
    stations ||--o{ anomaly_lifecycles : belongs_to

    stations ||--o{ recommendations : source_station
    stations ||--o{ recommendations : target_station
    station_hourly_metrics ||--o{ recommendations : source_or_target_metric
    agent_runs ||--o{ recommendations : generated_in

    agent_executions ||--|| workflow_request_outbox : queues

    recommendations ||--o{ recommendation_outbox : publishes
    agent_runs ||--o{ recommendation_outbox : emitted_by

    agent_runs ||--o{ recommendation_run_items : includes
    recommendations ||--o{ recommendation_run_items : associated_with
```

## How the tables participate in each flow

### 1. Historical data loading

`ingestion/preprocess.py` creates Parquet datasets. `database/repository.py`
loads station reference data into `stations` and hourly aggregates into
`station_hourly_metrics`.

### 2. Agent analysis

The coordinator creates one `agent_runs` record for each agent stage.

```text
station_hourly_metrics
  ├─ Demand Agent: reads prior hourly values; writes expected values/baseline metadata
  ├─ Anomaly Agent: reads actual values and baselines
  │    ├─ writes observations to station_anomalies
  │    └─ updates anomaly_lifecycles
  └─ Recommendation Agent: reads a selected hourly snapshot, station locations,
       and anomaly signals; writes recommendations
```

The stages run sequentially: Demand → Anomaly → Recommendation. A run's
`agent_run_id` identifies its agent execution, while its `pipeline_id` groups
the stages into one workflow.

### 3. Workflow request and Kafka delivery

When a user submits a workflow, the API inserts an `agent_executions` row and
a corresponding `workflow_request_outbox` row in the same database transaction.
The coordinator publishes pending outbox requests to Kafka, consumes the
request, runs the graph, and updates `agent_executions` with the result.
Recommendation events are similarly recorded in `recommendation_outbox` and
dispatched to Kafka. The outboxes let the system retry message delivery without
losing the durable database record.

### 4. API and dashboard reads

The API reads `stations` and `station_hourly_metrics` for historical charts,
`agent_executions` for workflow status, and `recommendations` joined to
`agent_runs`/`recommendation_run_items` for results. The dashboard calls the API;
it does not read PostgreSQL or consume Kafka directly.



## Explanation with an Example
Sure—let’s follow one example from loading the data through displaying a recommendation. Assume the selected date’s **latest eligible hourly snapshot is 8–9 AM**.

### 1. Load station and hourly data

BikeFlow loads two main data tables:

- `stations` contains Station A and Station B, including their coordinates.
- `station_hourly_metrics` contains their observed pickups and returns for each hour.

For this example, the 8–9 AM rows look like:

| Station | Pickups | Returns |
|---|---:|---:|
| A | 3 | 15 |
| B | 20 | 2 |

### 2. Submit the workflow

When the user asks for analysis of that date:

- `agent_executions` gets a row tracking the whole workflow: queued, running, completed, or failed.
- `workflow_request_outbox` gets the Kafka request to be sent.

The coordinator publishes that request to Kafka, receives it, and starts the agents.

### 3. Record each agent run

`agent_runs` tracks each individual agent stage. So one workflow can have a Demand run, an Anomaly run, and a Recommendation run, all associated with the same pipeline.

These are different levels of tracking:

- `agent_executions` = the overall submitted workflow
- `agent_runs` = each agent’s work within that workflow

### 4. Demand calculates expectations

The Demand Agent reads earlier matching station-hour observations and writes expected pickups and returns back onto the relevant rows in `station_hourly_metrics`.

Suppose the expected values are:

| Station | Expected pickups | Expected returns |
|---|---:|---:|
| A | 8 | 6 |
| B | 10 | 6 |

The observed values and baselines now sit together in `station_hourly_metrics` for the next stage to compare.

### 5. Anomaly records unusual activity

The Anomaly Agent compares actual values against those expectations:

- Station A: 15 returns versus 6 expected → possible return spike
- Station B: 20 pickups versus 10 expected → possible pickup spike

It writes individual findings to `station_anomalies`. `anomaly_lifecycles` separately tracks whether those patterns persist, escalate, expire, or resolve over time.

### 6. Recommendation records a possible transfer

The Recommendation Agent looks at the same hourly snapshot, station locations, and the anomaly signals. It may treat A as a possible source and B as a possible target—**if they’re close enough and meet the other criteria**.

It saves the suggestion in `recommendations`, including the stations, suggested bike count, priority, and explanation. `recommendation_run_items` links that recommendation to the agent run that generated or reused it. `recommendation_outbox` queues a Kafka event about the recommendation.

### 7. Show the result

The API reads the workflow status from `agent_executions` and the recommendation from `recommendations` and related run tables. The dashboard displays those API results.

One table is separate from this active flow: `processing_runs` is defined for tracking data-processing jobs, but the current Python processing path doesn’t appear to write to it.

That’s the table flow in a nutshell: **observations and baselines → anomalies and lifecycle → recommendation and event → API/dashboard**. The complete table reference is in `docs/database-tables.md`.