"""Submit a BikeFlow pipeline request to Kafka."""

from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone

from confluent_kafka import Producer


def main() -> None:
    parser = argparse.ArgumentParser(description="Submit a BikeFlow LangGraph pipeline")
    parser.add_argument("--pipeline-id", default=None, help="Optional caller-supplied pipeline ID")
    args = parser.parse_args()

    pipeline_id = args.pipeline_id or str(uuid.uuid4())
    topic = os.getenv("KAFKA_REQUEST_TOPIC", "bikeflow.pipeline.requests")
    producer = Producer({
        "bootstrap.servers": os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS", "localhost:29092"
        ),
        "client.id": "bikeflow-pipeline-submitter",
        "acks": "all",
        "enable.idempotence": True,
        "message.timeout.ms": 15000,
    })
    delivery_errors = []

    def on_delivery(error, _message):
        if error is not None:
            delivery_errors.append(str(error))

    request = {
        "event_type": "pipeline.requested",
        "pipeline_id": pipeline_id,
        "requested_at": datetime.now(timezone.utc).isoformat(),
        "workflow": "demand_anomaly_recommendation",
    }
    producer.produce(
        topic,
        key=pipeline_id,
        value=json.dumps(request),
        callback=on_delivery,
    )
    remaining = producer.flush(15)
    if remaining or delivery_errors:
        raise RuntimeError(
            f"Kafka did not confirm pipeline request delivery; remaining={remaining}, "
            f"errors={delivery_errors}"
        )

    print(f"Pipeline request submitted: {pipeline_id}", flush=True)
    print(f"Kafka topic: {topic}", flush=True)


if __name__ == "__main__":
    main()
