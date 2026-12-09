# BikeFlow Task Tracker

**Last reviewed:** December 9, 2026

Use this file as the source of truth for project task status. Refresh statuses
when work is completed or the project scope changes. The README should contain
project documentation, not the detailed task board.

## Completed

- [x] Build the historical CSV preprocessing and PostgreSQL loading pipeline.
- [x] Implement the Demand, Anomaly, and Recommendation agents.
- [x] Coordinate the agents with LangGraph and Kafka request/event handling.
- [x] Implement the read-only FastAPI service and historical activity dashboard.
- [x] Add Windows and macOS local setup instructions in [development.md](development.md).
- [x] Add focused unit tests for recommendation calculations and graph sequencing.
- [x] Shorten the README by removing setup/run examples and moving task tracking here.

## Open

- [ ] Expose recommendations through the API and dashboard, and make the selected date control which snapshot generates recommendations.
- [ ] Validate an end-to-end run with the actual PostgreSQL data and Kafka services; current validation covers unit tests and the workflow image build, not a live integrated run.
- [ ] Generate missing zero-activity station-hours in preprocessing rather than relying on a separate database backfill.

## Backlog

- [ ] Design safe workflow recovery, including idempotency before enabling stage retries, durable checkpoints, or a Kafka dead-letter queue.
- [ ] Add a workflow for operators to accept, reject, or complete recommendations.
- [ ] Integrate live station inventory and real-time trip or station data.
- [ ] Add operational monitoring for agents, the coordinator, and Kafka.

## Historical validation snapshot

The README previously recorded these database results from December 4, 2026.
They are historical evidence, not current live counts:

| Metric | Recorded value |
|---|---:|
| Stations | 2,474 |
| Station-hour metrics | 1,749,869 |
| Demand baseline records | 544,642 |
| Anomalies in a recorded run | 145,552 |
| Recommendations in a recorded run | 50 |

Verify database counts before using them in a presentation or report.
