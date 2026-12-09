# BikeFlow Dashboard and Workflow Verification

**Verified:** December 9, 2026  
**Environment:** Docker Compose on the local development machine

## Result

The rebuilt API, dashboard, and coordinator worker start successfully. The public station experience and login screen were verified in the desktop browser. Kafka connectivity and the worker consumer were checked without running a real agent job or changing operational records.

## Verification evidence

| Area | Result | Evidence |
|---|---|---|
| Docker services | PASS | Rebuilt `api-server`, `dashboard`, and `agents-worker`; API, dashboard, Kafka, and PostgreSQL reported healthy/running. |
| API startup | PASS | `/health` returned HTTP 200; new API routes registered. |
| Public station catalog | PASS | Unauthenticated `/api/v1/stations/map` returned 2,520 stations, paged at 250 per request. Station names, coordinates, live status and availability fields were visible in the dashboard. |
| GBFS timestamps | PASS | Invalid station-level `last_reported=86400` values now fall back to the valid GBFS feed timestamp. The sample inactive station remained `Offline`, with unavailable capacity and availability shown as `N/A`. |
| Role protection | PASS | Anonymous requests to overview, detailed service health, and agent-execution GET/POST endpoints returned HTTP 401. |
| Kafka | PASS | Request/event topics were provisioned; the coordinator consumer group was active with zero lag after consuming a valid harmless no-op message. |
| Execution schema | PASS | Applied only the additive `agent_executions` table and its two indexes. No destructive migration was run. |
| Desktop UI | PASS | Public map, station directory, and login screen rendered. The map displayed its basemap and station markers; the login screen contained no demo credentials. The duplicate Streamlit page list is hidden. |
| Regression tests | PASS | 8 focused station timestamp/mapping, route-planner, and coordinator tests passed. `git diff --check` passed. |

## Not exercised

- No real agent execution was submitted. `agent_executions` contains 0 rows.
- No route was generated. There are 50 pending recommendations, 0 routes, and no accepted recommendations to route.
- Manager/driver workflows requiring authenticated sessions were not exercised in the browser. Anonymous API role checks were verified.
- No realtime snapshots were written; `realtime_metrics` remains at 0 rows.
- Historical-to-GBFS station IDs are mapped only on a unique normalized-name and coordinate match within 25 m; ambiguous and unmatched stations remain unmapped.
- Route generation remains a straight-line heuristic, not road routing or an optimal vehicle-routing solver.

## Operational notes

- The existing orphan containers (`bikeflow-config-service` and `bikeflow-workflow-worker-1`) were left running and untouched.
- The first Kafka smoke-test command accidentally emitted malformed JSON. The worker logged a JSON parse error, committed that message, and published a `pipeline.failed` event without a pipeline ID. A corrected no-op message was then consumed successfully; no database records were changed. The event was not deleted from Kafka.
- The browser reported a blocked third-party Leaflet boat-marker script, but the station map, basemap, and station markers rendered.
