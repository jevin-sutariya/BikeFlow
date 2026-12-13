# Architecture

BikeFlow processes historical Citi Bike trip data into station-level metrics,
then runs the Demand, Anomaly, and Recommendation agents through a Kafka-
triggered LangGraph workflow. PostgreSQL stores the metrics and agent results.
The FastAPI service accepts date-targeted workflow requests, reports execution
status, and serves station, metric, and recommendation data to the Streamlit
dashboard.

## System overview

```mermaid
flowchart LR
    RAW["Historical Citi Bike ZIP/CSV"] --> SPARK["PySpark preprocessing"]
    SPARK --> PARQUET["Cleaned trips, events, stations, hourly metrics"]
    PARQUET --> LOADER["Database repository loader"]
    LOADER --> DB[("PostgreSQL")]

    DASHBOARD["Streamlit dashboard"] --> API["FastAPI"]
    API --> DB
    DB --> REQUEST_OUTBOX["Workflow request outbox"]
    REQUEST_OUTBOX --> REQUESTS[["Kafka request topic"]]
    REQUESTS --> WORKER["Coordinator worker"]
    WORKER --> GRAPH["LangGraph"]
    GRAPH --> DEMAND["Demand Agent"]
    DEMAND --> ANOMALY["Anomaly Agent"]
    ANOMALY --> RECOMMENDATION["Recommendation Agent"]

    DEMAND <--> DB
    ANOMALY <--> DB
    RECOMMENDATION <--> DB
    GRAPH --> EVENTS[["Kafka lifecycle event topic"]]
    DB --> RECOMMENDATION_OUTBOX["Recommendation outbox"]
    RECOMMENDATION_OUTBOX --> RECS[["Kafka recommendations topic"]]

    DB --> API
```

The preprocessing and agent workflow are separate paths: preprocessing builds
the historical metrics consumed by the agents. A user selects a target date in
the dashboard; Demand builds baselines from up to three prior comparable
weekday/hour observations. When those are unavailable, it falls back to prior
observations for the same station/hour across weekdays, then marks the baseline
low-confidence if only limited history is available. Anomaly evaluates
standard-confidence baselines only. Recommendation can still use low-confidence
baselines or observed flow alone, and labels those recommendations accordingly.
The agents evaluate the selected date, and Recommendation chooses the latest
eligible hourly snapshot on that date.

## Pipeline execution

```mermaid
sequenceDiagram
    participant UI as Dashboard
    participant API as FastAPI
    participant Requests as Kafka Request Topic
    participant Worker as Coordinator Worker
    participant Graph as LangGraph
    participant DB as PostgreSQL
    participant Demand as Demand Agent
    participant Anomaly as Anomaly Agent
    participant Recommendation as Recommendation Agent
    participant Events as Kafka Event Topic
    participant RecommendationTopic as Kafka Recommendations Topic

    UI->>API: POST /workflows with target_date
    API->>DB: Store execution and request outbox row
    Worker->>DB: Publish pending request outbox to Kafka
    Worker->>Requests: Publish agent_execution.requested
    Worker->>Requests: Consume request
    Worker->>Graph: Invoke with pipeline ID and target date
    Graph->>Demand: Run demand analysis
    Demand->>DB: Store target-date baselines and agent run
    Graph->>Events: Publish lifecycle events
    Graph->>Anomaly: Analyze target date
    Anomaly->>DB: Store anomalies and agent run
    Graph->>Recommendation: Generate target-date recommendations
    Recommendation->>DB: Store recommendations, run, and outbox rows
    Worker->>RecommendationTopic: Publish pending recommendation events
    Graph-->>Worker: Return completed or failed state
    Worker->>DB: Persist execution status and result summary
    UI->>API: GET /workflows/{execution_id}
    UI->>API: GET /recommendations?execution_id=...
```

Agent stages run sequentially because each stage depends on prior results.
Recommendation uses the Anomaly run from the same pipeline. Lifecycle event
publishing is best-effort. Each workflow gets one automatic retry. Completed
stages are reused by pipeline ID, while failed stages are re-run. Failed runs
remain visible through the API and can be requeued explicitly. Request and
recommendation outboxes preserve messages across worker restarts; outbox
delivery is at-least-once, and consumers should deduplicate using execution ID
or event ID.

## LangGraph coordinator

```mermaid
flowchart LR
    START --> Started["pipeline_started"]
    Started --> Demand["demand"]
    Demand -->|success| Anomaly["anomaly"]
    Demand -->|failure| Failed["failure"]
    Anomaly -->|success| Recommendation["recommendation"]
    Anomaly -->|failure| Failed
    Recommendation -->|success| Complete["complete"]
    Recommendation -->|failure| Failed
    Complete --> END
    Failed --> END
```

## Data model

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
    AGENT_RUNS ||--o{ RECOMMENDATION_OUTBOX : publishes
    AGENT_EXECUTIONS ||--o{ WORKFLOW_REQUEST_OUTBOX : publishes

    AGENT_EXECUTIONS {
        UUID execution_id PK
        DATE target_date
        TEXT status
    }
    WORKFLOW_REQUEST_OUTBOX {
        UUID execution_id PK
        JSONB payload
        TEXT status
    }
    RECOMMENDATION_OUTBOX {
        UUID outbox_id PK
        BIGINT recommendation_id
        TEXT pipeline_id
        TEXT status
    }
```

PostgreSQL is the persistent store for station data, hourly metrics, anomalies,
recommendations, and agent/processing run records. Recommendation quantities
are historical candidate suggestions, not measurements of bikes currently
available at a station.