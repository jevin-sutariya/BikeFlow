# Local Development Setup

This guide covers running the PostgreSQL-backed API and historical activity
dashboard locally. Run commands from the BikeFlow repository root. Docker is
not required.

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
