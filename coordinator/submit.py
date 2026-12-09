"""BikeFlow Pipeline Request Submitter.

Responsible for:
1. Accepting an optional pipeline identifier.
2. Creating a standardized pipeline execution request.
3. Publishing the request to the Kafka request topic.
4. Verifying successful message delivery.
5. Closing the producer connection.
"""

from __future__ import annotations

import argparse

from kafka_integration.events import create_pipeline_request
from kafka_integration.producer import BikeFlowProducer
from kafka_integration.topics import REQUEST_TOPIC


def main() -> None:
    # Defines the command-line arguments
    parser = argparse.ArgumentParser(
        description="Submit a BikeFlow LangGraph pipeline"
    )

    parser.add_argument(
        "--pipeline-id",
        default=None,
        help="Optional caller-supplied pipeline ID"
    )

    args = parser.parse_args()

    # Creates the pipeline execution request
    request = create_pipeline_request(args.pipeline_id)

    # Retrieves the pipeline identifier
    pipeline_id = request["pipeline_id"]

    # Establishes the Kafka producer connection
    producer = BikeFlowProducer()

    try:
        # Publishes the pipeline request
        producer.publish(
            topic=REQUEST_TOPIC,
            message=request,
            key=pipeline_id
        )

        # Displays the submitted pipeline details
        print(
            f"Pipeline request submitted: {pipeline_id}",
            flush=True
        )

        print(
            f"Kafka topic: {REQUEST_TOPIC}",
            flush=True
        )

    finally:
        # Closes the Kafka producer connection
        producer.close()


if __name__ == "__main__":
    main()
