# BikeFlow presentation plan (12-15 minutes)

Use the [current audit](INFRASTRUCTURE_AUDIT_2026.md) as the source of truth.
Commands below inspect existing services; results depend on the environment.
Do not run agent jobs, overwrite Spark output, or delete volumes in a live demo.

| Time | Show and say | Safe action / expected result | Concept and fallback |
|---|---|---|---|
| 0-1 min | BikeFlow compares historical demand and live public station availability. | Show the public map. | Data sources are separate; if GBFS is down, say current availability is unavailable. |
| 1-3 min | Explain API, PostgreSQL, Kafka, worker and dashboard boundaries. | Show `compose.yaml`; run `docker compose ps`. | Independent services; statuses are point-in-time. |
| 3-4 min | Spark preprocesses trip files with `local[*]`. | Show `ingestion/preprocess.py`, not a new job. | Parallel processing on one local runtime, not a distributed Spark cluster. |
| 4-5 min | PostgreSQL stores historical outputs; a volume persists files. | Show the audit's observed volume and replication findings. | Durability differs from replication and recovery. No tested automatic failover. |
| 5-7 min | Kafka carries requests and events; one worker consumes requests. | List topics using the audit command and inspect worker logs. | Producer/consumer decoupling; one broker and replication factor 1 are not HA. Do not publish a real workflow request. |
| 7-9 min | LangGraph intends Demand -> Anomaly -> Recommendation. | Show `coordinator/graph.py` and the audit blockers. | Orchestration and dependencies; the current pipeline is not verified and must not be presented as working. |
| 9-11 min | API provides public live station data and role-protected operations. | Show public map and API health; if authorized, show role-aware UI. | Request/response and access control. If not authorized, explain without exposing credentials. |
| 11-13 min | Monitoring probes report connectivity, not all containers. | If the new source has been deployed and an admin is signed in, show infrastructure page; otherwise show the test/audit. | Observability limits; unavailable metrics are N/A. |
| 13-15 min | Summarize failure modes and next steps. | Show pipeline and realtime persistence blockers in the audit. | No replicas, DLQ, periodic live snapshots, or tested end-to-end agent run. |

## Short script

“BikeFlow separates historical trip analysis from live station availability.
Kafka decouples requests from a worker, while LangGraph defines the intended
agent order. The current setup demonstrates service boundaries but does not
provide high availability. Our audit found agent/database contract defects, so
we will fix and test them against an isolated database before operating on
shared data.”

## Likely questions

- **Is Spark distributed across machines?** No. Current configuration uses
  `local[*]` inside a batch container.
- **Does the PostgreSQL volume provide HA or backup?** No. It persists files
  independently of a container but supplies neither replication nor a tested
  backup/recovery process.
- **Does Kafka retry failed workflows?** The worker commits failures; no
  automatic retry or dead-letter queue is implemented.
- **Are live GBFS snapshots persisted periodically?** No deployed poller or
  verified snapshot persistence was observed.
- **Can we prove the three-agent workflow works?** Not currently: constructor,
  SQL and schema mismatches block a safe end-to-end claim.