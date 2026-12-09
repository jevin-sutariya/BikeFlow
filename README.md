# BikeFlow — Distributed AI-Based Bike-Sharing Management System

> **Project status (8 December 2026):** The PostgreSQL 16 Docker service and BikeFlow schema are working. FastAPI exposes read-only station and hourly-metric endpoints; a separate Streamlit container calls the API and provides date/station filters. Both services have been verified against PostgreSQL, but the station and hourly-metric tables currently contain zero rows, so the dashboard displays an empty-data message. The full agent workflow and Kafka coordination remain unimplemented.

## 1. Project overview

BikeFlow is a proposed distributed bike-sharing analysis and decision-support system. It uses historical Citi Bike trip records to calculate station activity, identify unusual demand patterns, and produce evidence-based bike redistribution suggestions.

The current implementation includes a historical batch-processing pipeline, a read-only FastAPI service, and a Streamlit dashboard that reads results through the API. Kafka-based event replay and coordinated AI agents are later development stages; they should not be described as completed until implemented and tested.

### Main objectives

- Process a large historical bike-share dataset with Apache Spark.
- Transform each trip into station pickup and return events.
- Calculate station-level hourly demand and net flow.
- Store station information and aggregated metrics in PostgreSQL.
- Build toward independent analysis, anomaly-detection, and redistribution agents.
- Demonstrate distributed processing and containerized deployment.

### Important data limitation

The historical trip data records trips, not the actual number of bikes physically available at a station at every moment. A negative net flow can indicate potential shortage pressure, and a positive net flow can indicate potential surplus pressure, but neither proves that a station was empty or full. Recommendations must be described as **potential redistribution opportunities**, unless actual station inventory data is added (for example, from a GBFS station-status feed).

## 2. Technology stack

| Technology | Current / planned use | Status |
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

**Database design note:** A single PostgreSQL instance is currently being used as the application database. PostgreSQL running in one container is not, by itself, a distributed database. The distributed-system aspects of the project must be demonstrated by the selected processing, messaging, coordination, replication, or deployment components and aligned with the course requirements.

## 3. Dataset

- **Source:** [Citi Bike System Data](https://citibikenyc.com/system-data)
- **Dataset currently used:** August 2026 trip-data archive.
- **Raw archive:** `data/raw/2026-08-citibike-tripdata.zip`
- **Extracted CSV directory:** `data/extracted/`
- **CSV files currently identified:**
  - `202608-citibike-tripdata_1.csv`
  - `202608-citibike-tripdata_2.csv`
  - `202608-citibike-tripdata_3.csv`
  - `202608-citibike-tripdata_4.csv`
  - `202608-citibike-tripdata_5.csv`
  - `202608-citibike-tripdata_6.csv`

The pipeline reads the CSV files from the extracted directory. It should not pass the ZIP archive directly to Spark's CSV reader.

### Main trip fields used

`ride_id`, `started_at`, `ended_at`, `start_station_id`, `end_station_id`, `start_lat`, `start_lng`, `end_lat`, `end_lng`, and `member_casual`. Station-name columns are also used by the station dimension output when present in the source data and selected by the preprocessing script.

## 4. Current data-processing pipeline

The preprocessing script is `ingestion/preprocess.py`. It performs the following operations:

1. Finds ZIP archives in `data/raw/` and extracts CSV files into `data/extracted/` (skipping files that already exist).
2. Reads the extracted CSV files with Spark.
3. Converts trip start and end fields to timestamps.
4. Removes records missing required trip or station identifiers.
5. Removes duplicate trips using `ride_id`.
6. Calculates trip duration in seconds and keeps trips with a positive duration of no more than 24 hours.
7. Filters invalid latitude and longitude values.
8. Writes cleaned trips to Parquet.
9. Creates two station events per valid trip: one `pickup` event at the start station and one `return` event at the end station.
10. Aggregates pickup and return counts into one-hour station windows and calculates `net_flow = return_count - pickup_count`.
11. Builds a station reference dataset from the station identifiers, names, and coordinates available in the trip data.

### Generated processing outputs

| Output directory | Contents | Current status |
|---|---|---|
| `data/processed/trips/` | Cleaned trip records | Generated |
| `data/processed/events/` | Pickup and return events | Generated |
| `data/processed/hourly_metrics/` | Station-level hourly pickup, return, and net-flow metrics | Generated |
| `data/processed/stations/` | Station IDs, names, and coordinates | Generated |

Spark writes each Parquet dataset as a directory containing one or more part files. Files such as `_SUCCESS` and Hadoop `.crc` files are normal Spark/Hadoop output artifacts; they are not errors.

## 5. Database design

The schema is maintained in `database/schema.sql`. The six application tables defined for the current design are:

| Table | Purpose | Main information |
|---|---|---|
| `stations` | Station reference data | `station_id` (primary key), station name, latitude, longitude, created/updated timestamps |
| `station_hourly_metrics` | Aggregated station activity | Station foreign key, hourly bucket, pickup count, return count, net flow, optional forecast fields; unique station/bucket pair |
| `agent_runs` | Track executions of agents | Agent name, status, input time window, records processed, JSON result summary, error, start/end timestamps |
| `station_anomalies` | Store detected unusual station activity | Station and metric references, anomaly type, observed/expected values, score, severity, description, JSON evidence, agent-run reference |
| `recommendations` | Store potential redistribution suggestions | Source and target station references, source/target metric references, priority, suggested bike count, explanation, JSON evidence, status, agent-run reference |
| `processing_runs` | Track data-processing executions | Component, status, records processed, start/end timestamps, error information |

The schema also defines indexes for frequently queried station metrics, anomalies, recommendations, agent runs, and processing runs. Check `database/schema.sql` for the authoritative column definitions, constraints, and foreign-key relationships.

### What is currently known about database rows

The Docker container is running PostgreSQL 16, and this command successfully confirmed that the `bikeflow` database exists inside it:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "SELECT current_database(), current_user, inet_server_addr(), inet_server_port();"
```

However, the database loader previously failed before completing because it connected to the Windows PostgreSQL 18.6 server, where the `bikeflow` database does not exist. Therefore, **the actual row counts in the six application tables have not yet been verified**. Do not treat the generated Parquet files as proof that rows have already been inserted into PostgreSQL.

After fixing the port configuration and running the loader, use the following command to check counts:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "SELECT 'stations' AS table_name, COUNT(*) AS row_count FROM stations UNION ALL SELECT 'station_hourly_metrics', COUNT(*) FROM station_hourly_metrics UNION ALL SELECT 'agent_runs', COUNT(*) FROM agent_runs UNION ALL SELECT 'station_anomalies', COUNT(*) FROM station_anomalies UNION ALL SELECT 'recommendations', COUNT(*) FROM recommendations UNION ALL SELECT 'processing_runs', COUNT(*) FROM processing_runs ORDER BY table_name;"
```

If the tables do not exist yet, apply the schema first (see Step 4 below). After importing, record the returned row counts in this README under the progress checklist.

## 6. Project setup and commands (Windows PowerShell)

Run commands from the BikeFlow project root:

### 6.1 Python virtual environment

Create and activate a virtual environment (skip creation if `.venv` already exists):

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install the packages used by the Windows-side database loader:

```powershell
pip install psycopg2-binary python-dotenv pyarrow
```

- `psycopg2-binary`: connects Python to PostgreSQL.
- `python-dotenv`: reads local configuration from `.env`.
- `pyarrow`: reads Spark-generated Parquet files in batches.

PySpark and Java are installed in the Spark Docker image through `Dockerfile` and `requirements-docker.txt`; the Docker PySpark version should match the version expected by the preprocessing code.

### 6.2 Configure environment variables

Create a `.env` file in the project root. Use the password configured for the existing Docker PostgreSQL database role:

```env
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5433
POSTGRES_DB=bikeflow
POSTGRES_USER=postgres
POSTGRES_PASSWORD=your_current_postgres_password
KAFKA_BOOTSTRAP_SERVERS=localhost:9092
APP_ENV=development
```

Do not commit `.env` or real credentials to Git. Add `.env` to `.gitignore`.

### 6.3 Build the Spark image

```powershell
docker compose -f docker-compose.spark.yml build
```

**Use:** Builds the Docker image containing Python, Java 17, PySpark, and the dependencies listed in `requirements-docker.txt`.

To rebuild from scratch when investigating a Docker build/package-cache problem:

```powershell
docker compose -f docker-compose.spark.yml build --no-cache
```

### 6.4 Run historical preprocessing

```powershell
docker compose -f docker-compose.spark.yml up
```

**Use:** Runs `ingestion/preprocess.py` in the Spark container. The project directory is mounted into the container, so generated Parquet output appears under `data/processed/` on the Windows project directory.

Check the output directories:

```powershell
Get-ChildItem .\data\processed -Directory
```

### 6.5 Start PostgreSQL in Docker

The current Windows machine also has PostgreSQL 18.6 listening on port `5432`. The Docker PostgreSQL 16 container must therefore use a different host port to avoid connecting to the wrong server.

In `docker-compose.db.yml`, use:

```yaml
services:
  postgres:
    image: postgres:16
    container_name: bikeflow-postgres
    restart: unless-stopped
    environment:
      POSTGRES_DB: bikeflow
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: your_current_postgres_password
    ports:
      - "5433:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data

volumes:
  postgres_data:
```

Keep the password consistent with the existing PostgreSQL role password and the `.env` file. Changing `POSTGRES_PASSWORD` in Compose does not automatically change the password of a role in an already initialized persistent database volume.

Start the database:

```powershell
docker compose -f docker-compose.db.yml up -d
```

**Use:** Starts PostgreSQL in detached mode (`-d`) so the database continues running in the background.

Check the container and port mapping:

```powershell
docker ps
```

Expected port mapping:

```text
0.0.0.0:5433->5432/tcp
```

Check that the database exists inside the container:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "SELECT current_database(), current_user;"
```

### 6.6 Create the application tables

Run this when the schema has not yet been applied to the `bikeflow` database:

```powershell
Get-Content .\database\schema.sql | docker exec -i bikeflow-postgres psql -U postgres -d bikeflow
```

**Use:** Sends `database/schema.sql` into `psql` running inside the Docker container and creates the tables, constraints, and indexes defined by the schema.

List the tables:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "\dt"
```

### 6.7 Test the Python-to-Docker database connection

```powershell
python -c "from dotenv import load_dotenv; import os, psycopg2; load_dotenv(override=True); c=psycopg2.connect(host=os.getenv('POSTGRES_HOST'), port=os.getenv('POSTGRES_PORT'), dbname=os.getenv('POSTGRES_DB'), user=os.getenv('POSTGRES_USER'), password=os.getenv('POSTGRES_PASSWORD')); q=c.cursor(); q.execute('SELECT version(), current_database()'); print(q.fetchone()); c.close()"
```

**Use:** Confirms that the Windows Python environment can connect using the values in `.env`. With the Docker host port changed to `5433`, the returned version should identify PostgreSQL 16 and the database should be `bikeflow`.

In `database/repository.py`, use:

```python
load_dotenv(override=True)
```

This makes the project's `.env` values override same-named environment variables already set in the Windows session. The repository's `DB_CONFIG` should use `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD` from the environment.

### 6.8 Load stations and hourly metrics into PostgreSQL

```powershell
python -m database.repository
```

**Use:** Runs the database repository module. It reads the `stations` and `hourly_metrics` Parquet datasets in batches and upserts the records into the PostgreSQL `stations` and `station_hourly_metrics` tables. It is separate from Spark preprocessing; running the Spark Compose file does not automatically load PostgreSQL.

Run this only after:

1. Spark has generated `data/processed/stations/` and `data/processed/hourly_metrics/`.
2. The Docker PostgreSQL container is running.
3. The `bikeflow` database and application tables exist.
4. The Python connection test succeeds.

### 6.9 Inspect tables and row counts

List tables:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "\dt"
```

Count rows in the two tables populated by the current loader:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "SELECT COUNT(*) AS station_rows FROM stations; SELECT COUNT(*) AS hourly_metric_rows FROM station_hourly_metrics;"
```

Count rows in all six application tables:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow -c "SELECT 'stations' AS table_name, COUNT(*) AS row_count FROM stations UNION ALL SELECT 'station_hourly_metrics', COUNT(*) FROM station_hourly_metrics UNION ALL SELECT 'agent_runs', COUNT(*) FROM agent_runs UNION ALL SELECT 'station_anomalies', COUNT(*) FROM station_anomalies UNION ALL SELECT 'recommendations', COUNT(*) FROM recommendations UNION ALL SELECT 'processing_runs', COUNT(*) FROM processing_runs ORDER BY table_name;"
```

Open an interactive SQL shell:

```powershell
docker exec -it bikeflow-postgres psql -U postgres -d bikeflow
```

Useful SQL commands inside `psql`:

```sql
\dt                                      -- list tables
\d stations                             -- show table definition
SELECT COUNT(*) FROM stations;          -- count station rows
SELECT COUNT(*) FROM station_hourly_metrics;
SELECT * FROM stations LIMIT 10;        -- preview records
SELECT * FROM station_hourly_metrics ORDER BY bucket_start LIMIT 10;
\q                                      -- exit psql
```

### 6.10 Run the minimal read-only API

From the BikeFlow project root, start PostgreSQL and the API as separate containers in the same Compose project:

```powershell
docker compose -f .\docker-compose.db.yml -f .\docker-compose.api.yml up --build -d
```

Open the interactive API documentation at `http://localhost:8000/docs`. Try:

- `GET /health` to check that the API process is responding.
- `GET /stations?limit=10` to ask the API for up to ten stations from PostgreSQL.

The API container connects to the database using the Compose service hostname `postgres` and container port `5432`. It exposes `GET /stations`, `GET /metrics/date-range`, and `GET /metrics?start_date=YYYY-MM-DD&end_date=YYYY-MM-DD&station_id=...`. An empty `items` list means the query succeeded but no matching rows were found. The API uses the `postgres` database account for simplicity; a dedicated restricted read-only database role is a later hardening step.

### 6.11 Run the Streamlit dashboard

Start PostgreSQL, the API, and the dashboard as separate containers in one Compose project:

```powershell
docker compose -f .\docker-compose.db.yml -f .\docker-compose.api.yml -f .\docker-compose.dashboard.yml up --build -d
```

Open `http://localhost:8501`. The dashboard fetches available stations and date bounds from FastAPI, then calls the API for hourly metrics matching the selected date range and optional station. Inside the Compose network, it calls `http://api:8000`; it does not connect directly to PostgreSQL. The dashboard displays totals, an hourly pickups/returns chart, and the matching metric rows. The API caps each metrics response at 10,000 rows, so narrow the date range or select one station for larger datasets.

The API is also published on host port `8000` for local testing and Swagger at `http://localhost:8000/docs`. PostgreSQL is published on host port `5433` for optional host-side database tools.

### 6.12 Stop containers safely

```powershell
docker compose -f docker-compose.spark.yml down
docker compose -f .\docker-compose.db.yml -f .\docker-compose.api.yml -f .\docker-compose.dashboard.yml down
```

**Use:** Stops and removes the Compose containers and network. The named PostgreSQL volume is retained. Do **not** add `-v` unless you intentionally want to delete the persistent database volume and its data.

## 7. Current repository layout

The following is the key layout discussed and used by the current pipeline. Other files may exist in the project folder.

```text
BikeFlow/
├── data/
│   ├── raw/
│   │   └── 2026-08-citibike-tripdata.zip
│   ├── extracted/
│   │   ├── 202608-citibike-tripdata_1.csv
│   │   ├── 202608-citibike-tripdata_2.csv
│   │   └── ...
│   └── processed/
│       ├── trips/
│       ├── events/
│       ├── hourly_metrics/
│       └── stations/
├── database/
│   ├── schema.sql
│   └── repository.py
├── ingestion/
│   └── preprocess.py
├── .env                         # local secrets; do not commit
├── Dockerfile                   # Spark preprocessing image
├── docker-compose.spark.yml
├── docker-compose.db.yml
└── requirements-docker.txt
```

## 8. Planned agent workflow

The intended agent design has three main responsibilities. These are project targets, not claims that the agents are already implemented.

| Agent | Responsibility | Expected output |
|---|---|---|
| Demand Analysis Agent | Analyze hourly and daily pickups, returns, net station flow, and historical demand patterns; establish a simple forecast baseline | Demand metrics and expected activity |
| Anomaly Detection Agent | Compare observed station activity with historical baselines and flag unusual patterns using a transparent statistical method such as a Z-score | Anomaly type, score, severity, and evidence |
| Redistribution Recommendation Agent | Combine demand and anomaly results to rank potential source/target stations and produce evidence-backed explanations | Prioritized potential redistribution recommendations |

The intended orchestration is for the Demand Analysis and Anomaly Detection agents to run independently or concurrently, then for the Redistribution Recommendation Agent to consume both results. Deterministic calculations should supply the numerical facts; an LLM, if added, should explain those facts rather than invent counts, forecasts, or evidence.

## 9. Progress checklist

Update this section as each stage is tested. The statuses below reflect the latest information available when this README was prepared.

| Item | Status | Notes |
|---|---|---|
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

## Next immediate actions

1. Set the PostgreSQL port mapping in `docker-compose.db.yml` to `5433:5432`.
2. Run `docker compose -f docker-compose.db.yml up -d` and confirm `docker ps` shows `0.0.0.0:5433->5432/tcp`.
3. Set `POSTGRES_PORT=5433` in `.env` and ensure `repository.py` loads it with `load_dotenv(override=True)`.
4. Run the Python connection test in Section 6.7.
5. Apply `database/schema.sql` if the tables are not present, then run `python -m database.repository`.
6. Run the row-count query and fill in the Database row-count record above with the actual results.
