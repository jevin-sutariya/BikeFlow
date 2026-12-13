# Local Development Setup

This guide covers running the PostgreSQL-backed API and dashboard locally.
Read-only station and metrics pages need PostgreSQL; generating recommendations
also requires a reachable Kafka broker and a running coordinator worker.

## Docker Compose quick start

Set `POSTGRES_PASSWORD` in the project-root `.env` file, then run this from the
project root:

```bash
./start.sh
```

The script checks that Docker is running, creates the persistent Compose data
volumes if needed, starts PostgreSQL first, then starts Kafka, the database
migration, API, coordinator worker, and dashboard. Open `http://localhost:8501`
when the services are healthy. Stop the services with
`docker-compose --profile dashboard down`; this keeps the database and Kafka
volumes.

Load station data into PostgreSQL with:

```bash
./load_data.sh
```

The loader uses the existing processed Parquet files, or runs the Spark
preprocessor first if they are missing and raw ZIP/CSV files are available.
It starts PostgreSQL and applies the migration as needed. A workflow requires
station-hour metrics to be loaded before submitting a request.

## 1. Install and start PostgreSQL

If PostgreSQL is not installed, use the PostgreSQL installer on Windows or
Homebrew on macOS. Ensure `psql` is available on your `PATH`.

**Windows PowerShell** — find the PostgreSQL service, then start it using the
service name shown:

```powershell
Get-Service *postgres*
Start-Service "postgresql-x64-16"
```

Replace the example service name if your installed PostgreSQL version uses a
different one.

**macOS Terminal:**

```bash
brew install postgresql@16
brew services start postgresql@16
export PATH="$(brew --prefix postgresql@16)/bin:$PATH"
```

If PostgreSQL is already installed and running, skip installation and service
startup.

## 2. Create the local database

Open a PostgreSQL prompt.

**Windows PowerShell:**

```powershell
psql -U postgres -d postgres
```

**macOS Terminal:**

```bash
psql postgres
```

In the PostgreSQL prompt, create the application role and database, choosing
your own password:

```sql
CREATE ROLE bikeflow_app LOGIN PASSWORD 'choose-a-password';
CREATE DATABASE bikeflow OWNER bikeflow_app;
\q
```

Apply the schema once to a new database.

**Windows PowerShell:**

```powershell
psql -h 127.0.0.1 -U bikeflow_app -d bikeflow -f .\database\schema.sql
```

**macOS Terminal:**

```bash
psql -h 127.0.0.1 -U bikeflow_app -d bikeflow -f database/schema.sql
```

Enter the password when prompted. Skip database and schema creation if you
already have a BikeFlow database.

## 3. Configure the API

Create `.env` in the repository root with the database credentials:

```dotenv
POSTGRES_HOST=127.0.0.1
POSTGRES_PORT=5432
POSTGRES_DB=bikeflow
POSTGRES_USER=bikeflow_app
POSTGRES_PASSWORD=choose-a-password
KAFKA_BOOTSTRAP_SERVERS=localhost:29092
KAFKA_REQUEST_TOPIC=bikeflow.pipeline.requests
```

Replace the password and adjust the connection values if your local PostgreSQL
settings differ. Keep `.env` local; do not commit credentials.

## 4. Install Python dependencies

Create and activate a Python 3.11 virtual environment, then install the API
and dashboard requirements.

**Windows PowerShell:**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements-api.txt -r requirements-dashboard.txt
```

**macOS Terminal:**

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-api.txt -r requirements-dashboard.txt
```

## 5. Run the API and dashboard

Start the API in one terminal with the virtual environment active.

**Windows PowerShell:**

```powershell
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

**macOS Terminal:**

```bash
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
```

In a second terminal, activate the same virtual environment and start
Streamlit.

**Windows PowerShell:**

```powershell
streamlit run dashboard/app.py
```

**macOS Terminal:**

```bash
streamlit run dashboard/app.py
```

Open `http://localhost:8501`. The API is available at
`http://127.0.0.1:8000/docs`. Stop the API and dashboard with `Ctrl+C`.

## 6. Run a date-targeted recommendation workflow

Install the agent dependencies in the same Python environment:

```bash
python -m pip install -r requirements-agent.txt
```

Start a Kafka broker reachable at `localhost:29092`, then start the coordinator
worker from the repository root:

```bash
python -m coordinator.worker
```

The dashboard's **Generate recommendations for this date** action submits the
selected UTC date through `POST /workflows`. The API stores the execution and a
Kafka request-outbox record atomically; the worker publishes pending requests,
runs the graph, and persists status. Check progress at
`GET /workflows/{execution_id}` or through the dashboard. A failed workflow
can be requeued with `POST /workflows/{execution_id}/retry`. Demand uses up to
three prior comparable weekday/hour observations; when those are unavailable,
it falls back to prior observations for the same station/hour across weekdays.
Baselines with limited history are marked low-confidence and excluded from
anomaly detection. Recommendation can still use those baselines, or observed
flow without a baseline, and marks such results as low-confidence. Agents
evaluate the selected date, using the latest eligible hourly snapshot.

The worker publishes generated recommendations to Kafka from a PostgreSQL
outbox and keeps the database/API as the source of truth. Outbox events are
at-least-once; downstream consumers should deduplicate by event ID.
