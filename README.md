# BikeFlow

BikeFlow is a research prototype that analyzes historical NYC Citi Bike trips
to understand station demand and explore possible bicycle redistribution.

## Workflow

Historical Citi Bike trips are cleaned and aggregated by PySpark, then loaded
into PostgreSQL. A Kafka request starts the LangGraph workflow, which runs the
agents sequentially and stores their results in PostgreSQL:

```text
Historical trips -> PySpark -> station/hour metrics -> PostgreSQL
Kafka request -> LangGraph: Demand -> Anomaly -> Recommendation -> PostgreSQL
```

- **Demand Agent:** Calculates expected pickups and returns for each station,
  weekday, and hour using prior observations. It requires at least three
  comparable observations.
- **Anomaly Agent:** Compares observed pickups and returns with those
  baselines, then records qualifying spikes and drops with severity.
- **Recommendation Agent:** Uses anomaly-backed station surpluses and deficits
  to rank nearby candidate transfers. Suggestions are based on historical
  metrics, not actual bike inventory.

FastAPI provides read-only station and metric endpoints. The Streamlit
dashboard uses the API to display historical station activity. Workflow
lifecycle events are published through Kafka.

## Scope

The project uses historical data, not live station inventory. The dashboard
does not display recommendations or generate transfers from its selected date
range. Recommendations are candidate actions, not confirmed or dispatched
bike movements.

## Repository layout

| Directory | Purpose |
|---|---|
| `agents/` | Demand, anomaly, and recommendation agents |
| `coordinator/` | LangGraph workflow |
| `kafka_integration/` | Kafka requests, events, and consumers |
| `ingestion/` | Historical trip preprocessing and validation |
| `database/` | PostgreSQL schema and data access |
| `api/` | FastAPI service |
| `dashboard/` | Streamlit application |
| `tests/` | Unit tests |

## Development

See the [architecture guide](docs/architecture.md) for system and workflow
diagrams. For Windows and macOS instructions to set up PostgreSQL and run the
API and dashboard locally, see the [development guide](docs/development.md).
The full data and agent workflow also requires its supporting data and
services.

## Tests

Unit tests cover coordinator sequencing and recommendation calculations. There
is no end-to-end test of the complete workflow with PostgreSQL, Kafka, and
Spark.
