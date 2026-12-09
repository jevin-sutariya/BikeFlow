"""BikeFlow Kafka Event Inspector.

Responsible for:
1. Connecting to the Kafka event topic.
2. Reading agent and pipeline lifecycle events.
3. Supporting historical and real-time event inspection.
4. Displaying received events in a readable format.
5. Managing inspection timeouts.
6. Closing the consumer connection.
"""

from __future__ import annotations

import argparse
import json
import time
import uuid

from kafka import KafkaConsumer

from kafka_integration.topics import (
    BOOTSTRAP_SERVERS,
    EVENT_TOPIC
)


def main() -> None:

    # Defines the command-line arguments
    parser = argparse.ArgumentParser(
        description="Inspect BikeFlow Kafka events"
    )

    parser.add_argument(
        "--timeout",
        type=int,
        default=30
    )

    parser.add_argument(
        "--from-beginning",
        action="store_true"
    )

    args = parser.parse_args()

    # Establishes the Kafka consumer connection
    consumer = KafkaConsumer(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        group_id=f"bikeflow-event-inspector-{uuid.uuid4()}",
        auto_offset_reset=(
            "earliest" if args.from_beginning else "latest"
        ),
        enable_auto_commit=False,
        allow_auto_create_topics=False
    )

    # Subscribes to the lifecycle event topic
    consumer.subscribe([EVENT_TOPIC])

    print(
        f"Reading {EVENT_TOPIC} for up to "
        f"{args.timeout}s (Ctrl+C to stop).",
        flush=True
    )

    try:
        # Defines the inspection deadline
        deadline = time.monotonic() + args.timeout

        while time.monotonic() < deadline:

            # Receives available lifecycle events
            records = consumer.poll(
                timeout_ms=1000
            )

            for partition_records in records.values():
                for record in partition_records:

                    # Displays the received event metadata
                    print(
                        f"\nTopic: {record.topic} | "
                        f"Partition: {record.partition} | "
                        f"Offset: {record.offset}"
                    )

                    try:
                        # Deserializes and displays the event
                        event = json.loads(
                            record.value.decode("utf-8")
                        )

                        print(json.dumps(event, indent=2))

                    except (ValueError, UnicodeError):
                        # Displays non-JSON messages as text
                        print(
                            record.value.decode(
                                "utf-8",
                                errors="replace"
                            )
                        )

    except KeyboardInterrupt:
        print("\nEvent inspection stopped.")

    finally:
        # Closes the Kafka consumer connection
        consumer.close()


if __name__ == "__main__":
    main()
