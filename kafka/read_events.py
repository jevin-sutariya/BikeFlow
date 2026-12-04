"""Read recent BikeFlow workflow events from Kafka for debugging."""

from __future__ import annotations

import argparse
import json
import os
import uuid

from confluent_kafka import Consumer, KafkaError


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--timeout", type=int, default=30)
    parser.add_argument("--from-beginning", action="store_true")
    args = parser.parse_args()

    consumer = Consumer({
        "bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"),
        "group.id": f"bikeflow-event-inspector-{uuid.uuid4()}",
        "auto.offset.reset": "earliest" if args.from_beginning else "latest",
        "enable.auto.commit": False,
    })
    topic = os.getenv("KAFKA_EVENT_TOPIC", "bikeflow.agent.events")
    consumer.subscribe([topic])
    print(f"Reading {topic} for up to {args.timeout}s (Ctrl+C to stop).", flush=True)
    try:
        import time
        deadline = time.monotonic() + args.timeout
        while time.monotonic() < deadline:
            msg = consumer.poll(1.0)
            if msg is None:
                continue
            if msg.error():
                if msg.error().code() != KafkaError._PARTITION_EOF:
                    print(f"Kafka error: {msg.error()}")
                continue
            try:
                print(json.dumps(json.loads(msg.value().decode("utf-8")), indent=2))
            except Exception:
                print(msg.value().decode("utf-8", errors="replace"))
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
