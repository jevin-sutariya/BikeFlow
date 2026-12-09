"""Kafka worker that invokes the LangGraph BikeFlow agent pipeline."""

from __future__ import annotations

import json
import logging
import os
import signal
import uuid
from typing import Any

from coordinator.graph import build_bikeflow_graph
from kafka_integration.agent_publisher import KafkaEventPublisher
from kafka_integration.consumer import BikeFlowConsumer
from kafka_integration.topics import REQUEST_TOPIC

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("bikeflow.coordinator.worker")


def process_pipeline_request(
    request: Any,
    graph,
    publisher: KafkaEventPublisher,
) -> dict[str, Any] | None:
    """Validate and invoke a pipeline request; ignore unrelated event types."""
    if not isinstance(request, dict):
        raise ValueError("Pipeline request must be a JSON object")
    if request.get("event_type") != "pipeline.requested":
        logger.warning(
            "Ignoring unsupported request event: %s",
            request.get("event_type"),
        )
        return None

    pipeline_id = request.get("pipeline_id") or str(uuid.uuid4())
    if not isinstance(pipeline_id, str) or not pipeline_id.strip():
        raise ValueError("pipeline_id must be a non-empty string")
    requested_at = request.get("requested_at", "")
    if not isinstance(requested_at, str):
        raise ValueError("requested_at must be a string")

    logger.info("Starting BikeFlow pipeline %s", pipeline_id)
    result = graph.invoke({
        "pipeline_id": pipeline_id,
        "requested_at": requested_at,
    })
    logger.info(
        "Pipeline %s finished with status %s",
        pipeline_id,
        result.get("pipeline_status", "unknown"),
    )
    return result


def main() -> None:
    group_id = os.getenv(
        "KAFKA_COORDINATOR_GROUP",
        "bikeflow-langgraph-coordinator",
    )
    consumer = BikeFlowConsumer(topics=[REQUEST_TOPIC], group_id=group_id)
    publisher = KafkaEventPublisher()
    graph = build_bikeflow_graph(publisher)
    stopping = False

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    logger.info("Listening for pipeline requests on %s", REQUEST_TOPIC)
    try:
        while not stopping:
            records = consumer.consumer.poll(timeout_ms=1000, max_records=1)
            for partition_records in records.values():
                for record in partition_records:
                    request: Any = {}
                    try:
                        request = json.loads(record.value.decode("utf-8"))
                        process_pipeline_request(request, graph, publisher)
                    except Exception as exc:
                        logger.exception("Pipeline request failed")
                        request_pipeline_id = (
                            request.get("pipeline_id")
                            if isinstance(request, dict)
                            else None
                        )
                        publisher.publish({
                            "event_type": "pipeline.failed",
                            "pipeline_id": request_pipeline_id,
                            "error": str(exc)[:4000],
                        })
                    finally:
                        consumer.commit(record)
    finally:
        try:
            consumer.close()
        finally:
            publisher.close()
        logger.info("Coordinator worker stopped")


if __name__ == "__main__":
    main()
