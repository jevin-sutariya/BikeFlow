"""
Consumes historical station activity events from Kafka.

Responsibilities:
- Receives station activity events.
- Calculates deviations from expected station activity.
- Distributes processing across consumer group members.
- Commits offsets after successful processing.
- Reports consumer processing statistics.
"""

import argparse
import json
import time

from kafka_integration.consumer import BikeFlowConsumer
from kafka_integration.topics import STATION_ACTIVITY_TOPIC


STATION_CONSUMER_GROUP = "bikeflow-station-consumers"


def process_station_activity(message):
    # Validates the station activity event
    if message.get("event_type") != "station.activity":
        raise ValueError("Invalid station activity event")

    # Retrieves actual and expected station activity
    pickup_count = message["pickup_count"]
    return_count = message["return_count"]

    expected_pickups = message.get("expected_pickups")
    expected_returns = message.get("expected_returns")

    # Calculates deviations from expected activity
    pickup_deviation = (
        pickup_count - expected_pickups
        if expected_pickups is not None
        else None
    )

    return_deviation = (
        return_count - expected_returns
        if expected_returns is not None
        else None
    )

    # Returns the processed station activity
    return {
        "event_id": message["event_id"],
        "batch_id": message["batch_id"],
        "metric_id": message["metric_id"],
        "station_id": message["station_id"],
        "station_name": message["station_name"],
        "bucket_start": message["bucket_start"],
        "pickup_count": pickup_count,
        "return_count": return_count,
        "net_flow": message["net_flow"],
        "expected_pickups": expected_pickups,
        "expected_returns": expected_returns,
        "pickup_deviation": pickup_deviation,
        "return_deviation": return_deviation,
    }


def run_consumer(consumer_name, delay=0):
    # Initializes the station activity consumer
    consumer = BikeFlowConsumer(
        topics=[STATION_ACTIVITY_TOPIC],
        group_id=STATION_CONSUMER_GROUP,
    )

    messages_processed = 0
    partition_distribution = {}

    print(f"Consumer: {consumer_name}")
    print(f"Consumer group: {STATION_CONSUMER_GROUP}")
    print(f"Topic: {STATION_ACTIVITY_TOPIC}")

    try:
        # Receives and processes station activity events
        for record, message in consumer.consume():

            result = process_station_activity(message)

            print(
                f"\n{consumer_name} | "
                f"Partition: {record.partition} | "
                f"Offset: {record.offset}",
                flush=True,
            )

            print(json.dumps(result, indent=4), flush=True)

            # Introduces an optional processing delay
            if delay > 0:
                time.sleep(delay)

            # Commits the offset after successful processing
            consumer.commit(record)

            messages_processed += 1

            partition_distribution[record.partition] = (
                partition_distribution.get(record.partition, 0) + 1
            )

            print(
                f"Committed offset: {record.offset + 1} | "
                f"Total processed: {messages_processed}",
                flush=True,
            )

    except KeyboardInterrupt:
        print(f"\n{consumer_name} stopped.")

    finally:
        # Closes the consumer connection
        consumer.close()

        # Displays consumer processing statistics
        print("\nConsumer Processing Summary")

        print({
            "consumer_name": consumer_name,
            "consumer_group": STATION_CONSUMER_GROUP,
            "messages_processed": messages_processed,
            "partition_distribution": partition_distribution,
        })


def main():
    parser = argparse.ArgumentParser(
        description="Consumes historical station activity events"
    )

    parser.add_argument(
        "--name",
        default="station-consumer-1",
        help="Consumer instance name",
    )

    parser.add_argument(
        "--delay",
        type=float,
        default=0,
        help="Optional processing delay in seconds",
    )

    args = parser.parse_args()

    if not 0 <= args.delay <= 10:
        parser.error("Delay must be between 0 and 10 seconds")

    run_consumer(args.name, args.delay)


if __name__ == "__main__":
    main()
