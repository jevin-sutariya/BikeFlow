"""BikeFlow Kafka-Triggered LangGraph Coordinator Worker.

Responsible for:
1. Listening for pipeline execution requests from Kafka.
2. Validating incoming pipeline request events.
3. Executing the LangGraph agent workflow.
4. Publishing pipeline failure events.
5. Committing offsets after request processing.
6. Handling graceful worker shutdown.
"""

from __future__ import annotations

import json
import logging
import os
import signal
import uuid

from coordinator.graph import build_bikeflow_graph
from kafka_integration.consumer import BikeFlowConsumer
from kafka_integration.agent_publisher import KafkaEventPublisher
from kafka_integration.topics import REQUEST_TOPIC


# Configures coordinator logging
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)

logger = logging.getLogger("bikeflow.coordinator.worker")


def main() -> None:

    # Defines the coordinator consumer group
    group_id = os.getenv(
        "KAFKA_COORDINATOR_GROUP",
        "bikeflow-langgraph-coordinator"
    )

    # Establishes the Kafka consumer connection
    consumer = BikeFlowConsumer(
        topics=[REQUEST_TOPIC],
        group_id=group_id
    )

    # Establishes the Kafka event publisher
    publisher = KafkaEventPublisher()

    # Builds the LangGraph agent workflow
    graph = build_bikeflow_graph(publisher)

    stopping = False

    def request_stop(_signum, _frame):
        # Requests graceful worker shutdown
        nonlocal stopping
        stopping = True

    # Registers shutdown signal handlers
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    logger.info(
        "Listening for pipeline requests on %s",
        REQUEST_TOPIC
    )

    try:
        while not stopping:

            # Receives pipeline requests from Kafka
            records = consumer.consumer.poll(
                timeout_ms=1000,
                max_records=1
            )

            for partition_records in records.values():
                for record in partition_records:

                    request = {}
                    pipeline_id = None

                    try:
                        # Deserializes the pipeline request
                        request = json.loads(
                            record.value.decode("utf-8")
                        )

                        if not isinstance(request, dict):
                            request = {}
                            raise ValueError(
                                "Pipeline request must be a JSON object"
                            )

                        # Validates the request event type
                        if request.get("event_type") != "pipeline.requested":

                            logger.warning(
                                "Ignoring unsupported request event: %s",
                                request.get("event_type")
                            )

                        else:
                            # Retrieves the pipeline identifier
                            pipeline_id = (
                                request.get("pipeline_id")
                                or str(uuid.uuid4())
                            )

                            logger.info(
                                "Starting BikeFlow pipeline %s",
                                pipeline_id
                            )

                            # Defines the initial workflow state
                            initial_state = {
                                "pipeline_id": pipeline_id,
                                "requested_at": request.get(
                                    "requested_at", ""
                                )
                            }

                            # Executes the LangGraph workflow
                            result = graph.invoke(initial_state)

                            logger.info(
                                "Pipeline %s finished with status %s",
                                pipeline_id,
                                result.get(
                                    "pipeline_status", "unknown"
                                )
                            )

                    except Exception as exc:

                        # Records pipeline execution failures
                        logger.exception("Pipeline request failed")

                        # Publishes the pipeline failure event
                        publisher.publish({
                            "event_type": "pipeline.failed",
                            "pipeline_id": (
                                pipeline_id
                                or request.get("pipeline_id")
                            ),
                            "error": str(exc)[:4000]
                        })

                    # Commits the processed or failed request
                    consumer.commit(record)

    finally:

        # Closes the Kafka connections
        try:
            consumer.close()
        finally:
            publisher.close()

        logger.info("Coordinator worker stopped")


if __name__ == "__main__":
    main()
