"""Submit a BikeFlow pipeline request to Kafka."""

from __future__ import annotations

import argparse

from kafka_integration.events import create_pipeline_request
from kafka_integration.producer import BikeFlowProducer
from kafka_integration.topics import REQUEST_TOPIC


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Submit a BikeFlow agent pipeline"
    )
    parser.add_argument(
        "--pipeline-id",
        default=None,
        help="Optional caller-supplied pipeline ID",
    )
    args = parser.parse_args()
    request = create_pipeline_request(args.pipeline_id)
    pipeline_id = request["pipeline_id"]
    producer = BikeFlowProducer()
    try:
        producer.publish(
            topic=REQUEST_TOPIC,
            message=request,
            key=pipeline_id,
        )
        print(f"Pipeline request submitted: {pipeline_id}", flush=True)
        print(f"Kafka topic: {REQUEST_TOPIC}", flush=True)
    finally:
        producer.close()


if __name__ == "__main__":
    main()
