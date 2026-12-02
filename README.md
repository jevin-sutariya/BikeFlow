# BikeFlow – Distributed AI-Based Bike-Sharing Management System

**Project:** Distributed Systems Design (DSD)  
**Current development branch:** `features/agent-implementation`  
**Last documented progress:** December 2, 2026

BikeFlow is a distributed, AI-assisted bike-sharing management system. It processes Citi Bike trip data, stores station-level hourly activity in PostgreSQL, and uses specialized agents to analyse demand, detect unusual station activity, and recommend bike redistribution.

The project is being developed incrementally. The current implementation focuses on data ingestion and preprocessing, PostgreSQL persistence, and the Demand Analysis Agent. Anomaly detection, redistribution recommendations, orchestration, streaming integration, and the dashboard are subsequent development stages.

---

## 1. Project Objectives

BikeFlow aims to:

- Process bike-sharing trip records into station-level events and hourly metrics.
- Maintain historical station activity in PostgreSQL.
- Estimate expected pickups and returns using historical observations.
- Detect unusual demand or station conditions.
- Recommend moving bikes between stations when imbalances are identified.
- Coordinate specialized agents as part of a distributed workflow.
- Expose results through an API and dashboard.

The project uses Python, Apache Spark, PyArrow, PostgreSQL, Docker, and a modular agent/worker structure. Kafka and workflow orchestration are part of the planned distributed architecture; their integration is not yet complete.

## 2. Current Project Structure

The following is the established project layout. Some directories and modules are present as placeholders for later implementation.

```text
BikeFlow/
├── agents/
│   ├── anomaly/
│   │   ├── agent.py
│   │   └── worker.py
│   ├── demand/
│   │   ├── agent.py
│   │   └── worker.py
│   └── recommendation/
│       ├── agent.py
│       └── worker.py
├── api/
│   └── main.py
├── coordinator/
│   ├── graph.py
│   ├── state.py
│   └── workflow.py
├── dashboard/
│   └── app.py
├── database/
│   ├── connection.py
│   ├── repository.py
│   └── schema.sql
├── docs/
├── ingestion/
│   ├── download_data.py
│   ├── preprocess.py
│   ├── validate_data.py
│   └── validate_processed.py
├── kafka/
├── tests/
├── data/
│   ├── raw/
│   ├── extracted/
│   └── processed/
├── .env
├── .env.example
└── README.md
```

### Main module responsibilities

| Module | Responsibility | Current status |
|---|---|---|
| `ingestion/` | Download, validate, and preprocess trip data | Initial pipeline implemented and executed |
| `database/schema.sql` | Define relational database tables and constraints | Schema created and applied |
| `database/connection.py` | Provide the shared PostgreSQL connection | Connection utility implemented |
| `database/repository.py` | Load station and hourly Parquet data into PostgreSQL | Initial loader implemented; timezone handling must remain explicit for future reloads |
| `agents/demand/agent.py` | Calculate expected station pickups and returns | Implemented; historical-only version executed |
| `agents/demand/worker.py` | Run the Demand Agent and record execution status | Implemented and executed |
| `agents/anomaly/` | Detect unusual station activity | Pending implementation |
| `agents/recommendation/` | Recommend bike redistribution | Pending implementation |
| `coordinator/` | Coordinate agent execution and shared workflow state | Planned / placeholder modules |
| `kafka/` | Messaging and event-stream integration | Pending integration |
| `api/` | Expose BikeFlow functionality through an API | Pending implementation |
| `dashboard/` | Display station metrics, anomalies, and recommendations | Pending implementation |
| `tests/` | Automated tests | To be expanded |

---

## 3. Dataset

BikeFlow currently uses the August 2026 Citi Bike trip data downloaded from the Citi Bike System Data source:

<https://citibikenyc.com/system-data>

### Input data

- Archive: `data/raw/2026-08-citibike-tripdata.zip`
- Extracted CSV files: `data/extracted/202608-citibike-tripdata_1.csv` through `202608-citibike-tripdata_6.csv`
- The CSV data contains trip identifiers, bike type, start/end timestamps, station identifiers and names, coordinates, and rider type.

### Processed data

Spark preprocessing currently creates these Parquet datasets:

| Dataset | Contents |
|---|---|
| `data/processed/trips` | Validated and cleaned trip records |
| `data/processed/events` | Pickup and return events derived from trips |
| `data/processed/hourly_metrics` | Station-level hourly pickup, return, and net-flow metrics |
| `data/processed/stations` | Distinct station identifiers, names, and coordinates |

The hourly metric fields include:

- `station_id`
- `bucket_start`
- `pickup_count`
- `return_count`
- `net_flow`

The net-flow calculation is:

```text
net_flow = return_count - pickup_count
```

### Current processed-data counts

The following counts were verified during the current development session:

| Item | Count |
|---|---:|
| Stations | 2,474 |
| Existing station-hour metric rows | 1,195,771 |
| Distinct hourly timestamps in the initial processed dataset | 753 |

The trip/event processing pipeline validates required fields, parses timestamps, removes invalid or duplicate trips, filters implausible trip durations, and derives pickup and return events.

---

## 4. Timezone Handling and Database Timestamp Correction

Timezone handling is important because the source CSV timestamps do not include a timezone suffix. Citi Bike timestamps represent New York local time.

### Issue identified

The original Spark session used its default timezone (`America/Toronto` on the development machine). The Parquet `bucket_start` field was a timezone-naive timestamp. The initial database loader passed that naive Python datetime directly to PostgreSQL.

The PostgreSQL session timezone was `Etc/UTC`, so PostgreSQL interpreted the naive local timestamp as UTC. For example, the initial database value `2026-07-31 13:00:00+00` displayed as `09:00` in New York, even though the corresponding source/Parquet time represented `13:00` New York time.

### Correction completed

The existing `station_hourly_metrics.bucket_start` values were corrected in PostgreSQL by interpreting their original wall-clock values as `America/New_York` and converting them to UTC instants. The update was performed in place, preserving existing `metric_id` values. A backup table was created before the update:

```text
station_hourly_metrics_backup_tz_20261202
```

The correction was verified. The expected corrected range is:

| Field | Correct value |
|---|---|
| Earliest UTC timestamp | `2026-07-31 17:00:00+00` |
| Latest UTC timestamp | `2026-09-01 03:00:00+00` |
| Earliest New York local timestamp | `2026-07-31 13:00:00` |
| Latest New York local timestamp | `2026-08-31 23:00:00` |

The one-hour date boundary difference is expected: 11:00 PM on August 31 in New York is 3:00 AM on September 1 in UTC during daylight saving time.

### Required safeguards for future preprocessing and reloads

Use an explicit timezone in the Spark session rather than relying on the computer's default:

```python
.config("spark.sql.session.timeZone", "America/New_York")
```

When reading a timezone-naive Parquet `bucket_start` in the Python database loader, interpret it as New York local time before sending it to PostgreSQL. For example:

```python
from zoneinfo import ZoneInfo

NY_TIMEZONE = ZoneInfo("America/New_York")

# For a timezone-naive datetime read from Parquet:
bucket_start = row["bucket_start"].replace(tzinfo=NY_TIMEZONE)
```

**Important:** The existing PostgreSQL timestamps have already been corrected. Do not apply the four-hour correction again. Before running a future full reload, confirm that the Spark timezone and timezone-aware loader conversion are both in place. A reload should also reconcile stale rows rather than relying only on `ON CONFLICT`, which updates matching rows but does not remove rows absent from a new dataset.

---

## 5. PostgreSQL Database

BikeFlow uses PostgreSQL for persistent station, metric, agent, anomaly, and recommendation data.

### Development database connection

The Docker PostgreSQL container is named:

```text
bikeflow-postgres
```

The host port is `5433`, mapped to PostgreSQL's container port `5432`. A native Windows PostgreSQL installation uses host port `5432`, which is why the Docker container is exposed on `5433`.

The `.env` file contains local connection settings. Do not commit credentials. The expected variable names are:

```env
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
POSTGRES_DB=bikeflow
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_password
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
APP_ENV=development
```

Use `.env.example` as a safe template and keep the real `.env` file out of Git.

### Database tables

| Table | Purpose |
|---|---|
| `stations` | Station identifiers, names, coordinates, and timestamps |
| `station_hourly_metrics` | Observed hourly pickups, returns, net flow, and expected demand |
| `station_anomalies` | Detected anomalies and supporting evidence |
| `recommendations` | Suggested bike redistribution actions |
| `agent_runs` | Execution history and result summaries for agents |
| `processing_runs` | Execution history for data-processing components |

Important relationships include:

- `station_hourly_metrics.station_id` references `stations.station_id`.
- `station_hourly_metrics` has a unique constraint on `(station_id, bucket_start)`.
- `station_anomalies` references its station, metric, and agent run.
- `recommendations` references source/target stations, source/target metrics, and its agent run.

### Verified database state before zero-hour completion

The following database counts were verified after the timestamp correction and before the proposed missing-hour insertion:

| Table | Rows |
|---|---:|
| `stations` | 2,474 |
| `station_hourly_metrics` | 1,195,771 |
| `station_anomalies` | 0 |
| `recommendations` | 0 |
| `agent_runs` | 2 |

The two `agent_runs` records correspond to the initial leave-one-out Demand Agent run and the later historical-only Demand Agent run.

---

## 6. Missing Station-Hour Records – Identified, Not Yet Filled

The current hourly aggregation creates a row only when a station has at least one pickup or return event during an hour. Therefore, a missing station-hour is not explicitly represented as a zero-activity hour.

A PostgreSQL query generated the expected hourly range independently for each station, from that station's first observed hour to its last observed hour. It did not assume every station was active for the full month.

The measured result was:

| Measurement | Rows |
|---|---:|
| Expected station-hours within station-specific ranges | 1,749,869 |
| Existing station-hour rows | 1,195,771 |
| Missing station-hour rows | 554,098 |
| Missing share | Approximately 31.66% |

### Planned correction

Insert the missing station-hour records with:

```text
pickup_count = 0
return_count = 0
net_flow = 0
expected_pickups = NULL
expected_returns = NULL
forecast_method = NULL
```

The insertion SQL has been prepared, but **the missing-hour rows have not yet been confirmed as inserted**. The current database counts and Demand Agent results in this README are from before that insertion.

After inserting the rows, verify the metric count and zero-activity rows, rerun the Demand Agent, and confirm that the forecast coverage changes as expected.

The long-term preprocessing pipeline should generate these station-hour rows itself so that future rebuilds and database reloads do not recreate the gap. The station-specific first-to-last-event range is a practical approximation; it does not prove that a station was continuously installed and available throughout that entire interval.

---

## 7. Demand Analysis Agent

The Demand Agent calculates expected station pickups and returns using historical observations from the same station, weekday, and local hour.

### Current forecasting logic

The current implementation uses a historical-only rolling window:

```sql
PARTITION BY
    station_id,
    local_day_of_week,
    local_hour
ORDER BY
    bucket_start,
    metric_id
ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING
```

The expected values are calculated separately:

```text
expected_pickups = average of previous pickup_count observations
expected_returns = average of previous return_count observations
```

A baseline is written only when at least three previous observations are available. The current observation and all future observations are excluded. Local weekday and hour are derived using `America/New_York`.

Current forecast method identifier:

```text
weekday_hour_historical_mean_min3
```

### Why historical-only forecasting is used

The earlier implementation used a leave-one-out average. It excluded the current observation but included observations from later dates. That is suitable for retrospective comparison but introduces future-data leakage when simulating online forecasting.

The current historical-only implementation is more appropriate for a real-time-style workflow because each record uses only observations that would have been available before that hour.

### Latest completed Demand Agent run

The latest run completed successfully with these results, before missing station-hours were inserted:

| Metric | Result |
|---|---:|
| Total metric rows | 1,195,771 |
| Rows updated | 1,195,771 |
| Rows with a usable baseline | 268,428 |
| Rows without a usable baseline | 927,343 |
| Baseline coverage | Approximately 22.45% |
| Minimum previous observations | 3 |
| Timezone | `America/New_York` |
| Forecast method | `weekday_hour_historical_mean_min3` |

The lower coverage compared with the earlier implementation is expected because future observations are no longer allowed in a baseline. The missing station-hours can also reduce or distort historical coverage until zero-activity records are added.

### Run the Demand Agent

From the project root, with the virtual environment activated and PostgreSQL available:

```powershell
python -m agents.demand.worker
```

The worker creates an `agent_runs` record, runs the agent, stores its result summary and status, and handles failures. Transaction management is handled by the worker; the agent itself does not commit.

### Verify Demand Agent results

```sql
SELECT
    COUNT(*) AS total_metrics,
    COUNT(*) FILTER (
        WHERE forecast_method =
            'weekday_hour_historical_mean_min3'
    ) AS metrics_with_baseline,
    COUNT(*) FILTER (
        WHERE forecast_method IS NULL
    ) AS metrics_without_baseline
FROM station_hourly_metrics;
```

Inspect recent executions:

```sql
SELECT
    agent_name,
    status,
    records_processed,
    input_window_start,
    input_window_end,
    result_summary,
    started_at,
    completed_at
FROM agent_runs
ORDER BY started_at DESC
LIMIT 5;
```

Inspect sample forecasts in New York local time:

```sql
SELECT
    station_id,
    bucket_start AT TIME ZONE 'America/New_York' AS local_time,
    pickup_count,
    expected_pickups,
    return_count,
    expected_returns,
    forecast_method
FROM station_hourly_metrics
WHERE forecast_method =
    'weekday_hour_historical_mean_min3'
ORDER BY bucket_start
LIMIT 15;
```

---

## 8. Development Environment and Useful Commands

The project is developed on Windows using PowerShell, VS Code, Python, and Docker Desktop.

### Activate the Python virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks script execution, use an appropriate execution-policy setting for the current user or run the environment's Python executable directly:

```powershell
.\.venv\Scripts\python.exe --version
```

### Check Docker containers

```powershell
docker ps
```

### Inspect the PostgreSQL container logs

```powershell
docker logs bikeflow-postgres
```

### Connect to PostgreSQL using the project configuration

```powershell
python -c "from database.connection import get_db_connection; c=get_db_connection(); q=c.cursor(); q.execute('SELECT version()'); print(q.fetchone()[0]); c.close()"
```

### Inspect Git status and branches

```powershell
git status
git branch -vv
git log --oneline --decorate --graph --all -15
```

### Current development branch

Agent implementation is being developed on:

```text
features/agent-implementation
```

The database setup work is also available on the `features/database-setup` branch. Coordinate branch merges with the team before integrating changes.

---

## 9. Git and Data Safety

Large raw, extracted, and processed datasets should not be committed to the repository. The real `.env` file must also remain untracked.

Recommended `.gitignore` entries:

```gitignore
# Secrets and local environment
.env
.env.*
!.env.example

# Local datasets
/data/raw/*
/data/extracted/*
/data/processed/*
/data/samples/*

# Preserve empty data directories, if required
!/data/raw/.gitkeep
!/data/extracted/.gitkeep
!/data/processed/.gitkeep
!/data/samples/.gitkeep

# Python
.venv/
__pycache__/
*.py[cod]
.pytest_cache/
```

Before committing, inspect exactly what will be staged:

```powershell
git status
git diff --stat
git diff -- .gitignore README.md
```

Do not stage `.env`, raw data, extracted CSV files, or processed Parquet datasets.

**Database safety:** Do not run `docker compose down -v` or remove the PostgreSQL Docker volume as part of routine development. These operations can delete the database's persistent data. The timezone backup table should also be retained until the corrected data pipeline and forecasts have been fully validated.

---

## 10. Current Progress Summary

| Component | Status | Notes |
|---|---|---|
| Citi Bike data download and extraction | Completed | August 2026 data extracted into six CSV files |
| Spark trip preprocessing | Initial implementation completed | Trips, events, stations, and hourly metrics generated |
| PostgreSQL schema | Completed | Core six-table schema created |
| Station and hourly metric loading | Completed initially | 2,474 stations and 1,195,771 metric rows loaded |
| Database timestamp correction | Completed and verified | Existing metric timestamps converted to correct UTC instants; IDs preserved |
| Demand Agent – initial version | Completed, superseded | Leave-one-out baseline included future observations |
| Demand Agent – historical-only version | Completed and executed | Uses previous observations only; minimum three samples |
| Missing station-hour analysis | Completed | 554,098 missing hours identified within station-specific ranges |
| Insert missing zero-activity hours | Pending verification | SQL prepared; do not assume the rows have been inserted |
| Recalculate demand after zero-hour insertion | Pending | Rerun Demand Agent after data completeness correction |
| Anomaly Detection Agent | Pending | Implement after demand data is finalized |
| Recommendation Agent | Pending | Implement after anomaly detection |
| Coordinator / workflow orchestration | Pending | Agent orchestration not yet completed |
| Kafka integration | Pending | Streaming/messaging integration not yet completed |
| API | Pending | Not yet completed |
| Dashboard | Pending | Not yet completed |
| Automated tests | Pending / to be expanded | Add unit and integration coverage |

---

## 11. Immediate Next Steps

1. Insert the 554,098 missing station-hour rows with zero pickups, zero returns, and zero net flow, using each station's first-to-last-observed-hour range.
2. Verify the final metric count against the expected 1,749,869 rows and check the zero-activity count.
3. Rerun the historical-only Demand Agent against the completed hourly dataset.
4. Review baseline coverage and sample expected-demand values, including generated zero-activity hours.
5. Implement and test the Anomaly Detection Agent.
6. Implement the Recommendation Agent and then connect the agents through the coordinator.
7. Update the preprocessing pipeline so future full rebuilds generate the same complete station-hour dataset automatically.

---

## 12. Important Current-State Notes

- The PostgreSQL database has already had its timestamp values corrected. Do not apply another four-hour shift.
- The current Demand Agent run was completed before zero-activity hours were added. Its reported 268,428 usable baselines must be recalculated after the hourly dataset is completed.
- The missing-hour insertion is proposed but not confirmed as executed in the current project state documented here.
- The current observed hourly metric dataset includes only station-hours with at least one event. This is a known data-completeness limitation.
- The station-specific first-to-last-event range is an approximation of station availability. More accurate station opening/closing dates would improve the generated zero-hour coverage if such metadata becomes available.
- Preserve the database volume and the timezone backup table until the corrected ingestion, loading, and forecasting pipeline has been validated end to end.
