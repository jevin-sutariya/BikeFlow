"""Kafka-triggered LangGraph coordinator worker."""

from __future__ import annotations

import json
import logging
import os
import signal
import uuid

from confluent_kafka import Consumer, KafkaError

from coordinator.graph import build_bikeflow_graph
from kafka.events import KafkaEventPublisher

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("bikeflow.coordinator.worker")


def main() -> None:
    request_topic = os.getenv("KAFKA_REQUEST_TOPIC", "bikeflow.pipeline.requests")
    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        "group.id": os.getenv("KAFKA_COORDINATOR_GROUP", "bikeflow-langgraph-coordinator"),
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
        "allow.auto.create.topics": True,
    })
    publisher = KafkaEventPublisher()
    graph = build_bikeflow_graph(publisher)
    stopping = False

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    consumer.subscribe([request_topic])
    logger.info("Listening for pipeline requests on %s", request_topic)

    try:
        while not stopping:
            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                logger.error("Kafka consumer error: %s", message.error())
                continue

            request = {}
            try:
                request = json.loads(message.value().decode("utf-8"))
                if request.get("event_type") != "pipeline.requested":
                    logger.warning("Ignoring unsupported request event: %s", request.get("event_type"))
                    consumer.commit(message=message, asynchronous=False)
                    continue

                pipeline_id = request.get("pipeline_id") or str(uuid.uuid4())
                logger.info("Starting BikeFlow pipeline %s", pipeline_id)
                initial_state = {
                    "pipeline_id": pipeline_id,
                    "requested_at": request.get("requested_at", ""),
                }
                result = graph.invoke(initial_state)
                logger.info(
                    "Pipeline %s finished with status %s",
                    pipeline_id,
                    result.get("pipeline_status", "unknown"),
                )
                consumer.commit(message=message, asynchronous=False)

            except Exception as exc:
                logger.exception("Pipeline request failed")
                publisher.publish({
                    "event_type": "pipeline.failed",
                    "pipeline_id": request.get("pipeline_id"),
                    "error": str(exc)[:4000],
                })
                # Commit the poison/failed request so the service does not
                # endlessly replay it. Inspect agent_runs and submit a new ID
                # after correcting the error.
                try:
                    consumer.commit(message=message, asynchronous=False)
                except Exception:
                    logger.exception("Could not commit failed request offset")

    finally:
        consumer.close()
        publisher.close()
        logger.info("Coordinator worker stopped")


if __name__ == "__main__":
    main()
