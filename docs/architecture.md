# Architecture

BikeFlow processes historical Citi Bike trip data into station-level metrics,
then runs the Demand, Anomaly, and Recommendation agents through a Kafka-
triggered LangGraph workflow. PostgreSQL stores the metrics and agent results.
The FastAPI service exposes read-only station and metric endpoints for the
Streamlit historical activity dashboard.

## System overview

```mermaid
flowchart LR
    RAW["Historical Citi Bike ZIP/CSV"] --> SPARK["PySpark preprocessing"]
    SPARK --> PARQUET["Cleaned trips, events, stations, hourly metrics"]
    PARQUET --> LOADER["Database repository loader"]
    LOADER --> DB[("PostgreSQL")]

    SUBMIT["Pipeline submitter"] --> REQUESTS[["Kafka request topic"]]
    REQUESTS --> WORKER["Coordinator worker"]
    WORKER --> GRAPH["LangGraph"]
    GRAPH --> DEMAND["Demand Agent"]
    DEMAND --> ANOMALY["Anomaly Agent"]
    ANOMALY --> RECOMMENDATION["Recommendation Agent"]

    DEMAND <--> DB
    ANOMALY <--> DB
    RECOMMENDATION <--> DB
    GRAPH --> EVENTS[["Kafka lifecycle event topic"]]

    DB --> API["FastAPI read-only API"]
    API --> DASHBOARD["Streamlit historical activity dashboard"]
```

The preprocessing and agent workflow are separate paths: preprocessing builds
the historical metrics consumed by the agents. The dashboard reads historical
metrics through the API; it does not display or trigger recommendations.

## Pipeline execution

```mermaid
sequenceDiagram
    participant Submitter as Pipeline Submitter
    participant Requests as Kafka Request Topic
    participant Worker as Coordinator Worker
    participant Graph as LangGraph
    participant DB as PostgreSQL
    participant Demand as Demand Agent
    participant Anomaly as Anomaly Agent
    participant Recommendation as Recommendation Agent
    participant Events as Kafka Event Topic

    Submitter->>Requests: Publish pipeline.requested
    Worker->>Requests: Consume request
    Worker->>Graph: Invoke with pipeline ID
    Graph->>Demand: Run demand analysis
    Demand->>DB: Store baselines and agent run
    Graph->>Events: Publish lifecycle events
    Graph->>Anomaly: Run anomaly detection
    Anomaly->>DB: Store anomalies and agent run
    Graph->>Recommendation: Generate recommendations
    Recommendation->>DB: Store recommendations and agent run
    Graph-->>Worker: Return completed or failed state
    Worker->>Requests: Commit offset after processing attempt
```

Agent stages run sequentially because each stage depends on prior results.
Recommendation uses the Anomaly run from the same pipeline. Lifecycle event
publishing is best-effort. The worker commits the request offset after each
processing attempt; the workflow has no automatic retry or dead-letter queue.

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
```

PostgreSQL is the persistent store for station data, hourly metrics, anomalies,
recommendations, and agent/processing run records. Recommendation quantities
are historical candidate suggestions, not measurements of bikes currently
available at a station.