# Infrastructure and workflow audit

Observed December 9, 2026 on a shared local Docker host. Counts are snapshots,
not ongoing monitoring. Do not remove containers, volumes, or data based on
this report. Existing completion documents may describe older versions.

## Status

| Area | Result | Evidence or limitation |
|---|---|---|
| Current Compose services | PARTIAL | PostgreSQL, Kafka, API, dashboard and agent worker were running. PostgreSQL, Kafka, API and dashboard reported healthy; worker has no health check. `spark-preprocess` is an optional batch profile and was not running. |
| Extra containers | PARTIAL | An older `workflow-worker` was running on `bikeflow_default` and logged Kafka DNS errors; stopped older containers also existed. They were not changed. |
| Agent workflow | FAIL | Actual demand and anomaly constructors reject the configuration dataclasses passed by the coordinator. Additional incompatible SQL/schema contracts are listed below. No real workflow was run. |
| GBFS | PASS / PARTIAL | External status feed and public station endpoint returned HTTP 200; one snapshot contained 2,520 stations. Availability is fetched on demand; periodic snapshot storage is not verified. |
| PostgreSQL resilience | PARTIAL | The database uses external volume `bikeflow_postgres_data`, but the observed server was primary with zero replication connections and archive mode off. Persistence is not replication, backups, or automatic failover. |
| Kafka resilience | PARTIAL | One broker; the two application topics each had one partition and replication factor 1. The worker group was active with lag 0 at inspection. No broker high availability is configured. |
| Spark | PARTIAL | `ingestion/preprocess.py` explicitly uses `local[*]`: local Spark execution, not a master/worker cluster. It overwrites output; it was not run against existing data. |
| Dashboard infrastructure view | PARTIAL | Source changes add an admin-only view using the existing authenticated PostgreSQL, Kafka and GBFS probes. Container state, counts, replicas, network, CPU and memory are N/A without a collector. Source tests are not deployment verification. |
| Isolated pipeline integration | PARTIAL | A disposable PostgreSQL instance reproduced the demand SQL failure; after the targeted fix, four synthetic station-hours produced one expected baseline. Anomaly and recommendation integration were not run. No live agent output was written. |

## Why the agent workflow is blocked

- `coordinator/agent_execution.py` passes `DemandConfig` and `AnomalyConfig`
  dataclasses to constructors that call `.get`; actual construction raises
  `AttributeError`. Mock-only coordinator tests do not catch this.
- The demand group SQL parameter order was corrected and group failures now
  propagate instead of returning success. Demand still commits each group
  separately, so a failed run may have partial writes. Forecast methods written
  by demand do not match the baseline method filtered by downstream agents.
- The anomaly lifecycle implementation expects columns not present in the
  observed `station_anomalies` table. Its conflict target has no corresponding
  unique constraint; historical duplicates exist. It also writes unexpected
  anomaly types and substitutes differences for observed/expected values.
- Standalone demand and anomaly workers use obsolete constructor/result
  contracts. The realtime snapshot writer does not match the observed
  `realtime_metrics` schema and GBFS station IDs require careful mapping.

These are not safe to fix by adding a unique constraint or resetting data.
Correct the contracts together, test deterministic demand/anomaly/recommendation
cases in a separately named disposable database, and obtain approval before
running any migration or real agent job against shared data.

## Actual flow and boundaries

Historical: archives/CSVs -> local Spark preprocessing -> Parquet -> database
loader -> intended demand -> anomaly -> recommendation stages -> API/dashboard.
The agent transitions are **not currently verified**. Preprocessing overwrites
its output, so check the target and obtain approval before running it.

Live public stations: Citi Bike GBFS station information/status -> API station
catalog -> dashboard. There is no deployed GBFS polling service in the
current Compose file, and no verified periodic snapshot persistence or Kafka
stream for live observations. At inspection `realtime_metrics` contained zero
rows. An unavailable or missing feed must not be replaced with historical
availability.

Agent requests: authenticated dashboard -> FastAPI -> Kafka request topic ->
worker -> LangGraph sequential stages -> PostgreSQL and Kafka events. The worker
commits failed messages too; no automatic retry or dead-letter queue is
implemented. Kafka's Compose configuration does not explicitly configure a
durable broker-data volume; image-managed anonymous volumes may exist and must
not be confused with a tested backup or persistence guarantee.

## Safe inspection commands

Run from the repository root in PowerShell; these are read-only inspections:

```powershell
docker compose ps
docker compose logs --tail 50 agents-worker
docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 --list
Invoke-WebRequest http://localhost:8080/health
Invoke-WebRequest http://localhost:8501/_stcore/health
```

Services and addresses depend on the current environment. Check
`compose.yaml` and `.env` first; never print secrets. A running process is not
proof that its workflow is correct. Do not use `down -v`, delete volumes, run
Spark overwrite, or submit agents on shared data as a demonstration.

## Monitoring implementation

The admin navigation contains **Distributed System / Infrastructure**.
It calls the existing role-protected `/api/v1/health/services` endpoint with
the session token. The endpoint probes PostgreSQL, Kafka metadata and the
merged GBFS feed; an empty merged feed is now reported as an error rather than
success. A probe indicates connectivity at that moment, not container health.
The view does not mount a Docker socket, and no Docker metrics are invented.
Managers can access the existing service-health endpoint but not the new
admin-only navigation item; drivers are denied by the API.

## Verification and remaining work

Focused source tests cover demand parameter ordering and error propagation,
authentication headers, empty GBFS reporting, driver denial, and
admin/manager/driver navigation. They use mocks; the demand SQL fix was also
checked with synthetic data in disposable PostgreSQL. A separate read-only
dashboard preview rendered the public map in a desktop browser; authenticated
desktop navigation and live infrastructure metrics were not verified.
Existing services were not rebuilt as part of these source changes. Next:
remaining isolated pipeline integration and repairs, then authenticated
desktop/API verification and deployment only after approval. More detailed
folder-level and end-to-end documentation remains outstanding.
