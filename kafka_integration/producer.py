"""BikeFlow Kafka Producer.

Responsible for:
1. Establishing a connection to the Kafka broker.
2. Serializing messages and message keys.
3. Publishing messages to the specified Kafka topics.
4. Verifying message delivery through broker acknowledgements.
5. Preventing duplicate messages caused by producer retries.
6. Flushing pending messages before closing.
"""

import json

from kafka import KafkaProducer

from kafka_integration.topics import (
    BOOTSTRAP_SERVERS,
    TEST_DEMAND_TOPIC
)


class BikeFlowProducer:

    def __init__(self):
        # Establishes the Kafka producer connection
        self.producer = KafkaProducer(
            bootstrap_servers=BOOTSTRAP_SERVERS,
            client_id="bikeflow-producer",
            acks="all",
            enable_idempotence=True,
            request_timeout_ms=10000,
            delivery_timeout_ms=15000
        )

    def publish(self, topic, message, key=None):
        # Serializes the message into bytes
        serialized_message = json.dumps(
            message, default=str
        ).encode("utf-8")

        # Serializes the message key into bytes
        serialized_key = (
            str(key).encode("utf-8") if key is not None else None
        )

        # Publishes the message to the specified topic
        future = self.producer.send(
            topic=topic,
            value=serialized_message,
            key=serialized_key
        )

        # Waits for delivery confirmation from the broker
        metadata = future.get(timeout=20)

        # Displays the published message details
        print(
            f"Published to {metadata.topic} | "
            f"Partition: {metadata.partition} | "
            f"Offset: {metadata.offset}"
        )

        return metadata

    def close(self):
        try:
            # Flushes pending messages
            self.producer.flush(timeout=5)

        finally:
            # Closes the Kafka producer connection
            self.producer.close(timeout=5)


if __name__ == "__main__":
    producer = BikeFlowProducer()

    # Defines a sample demand event
    message = {
        "event_type": "demand_calculated",
        "station_id": "ST101",
        "hour": "2026-08-15T08:00:00",
        "expected_pickups": 22,
        "expected_returns": 10
    }

    try:
        # Publishes the sample demand event
        producer.publish(
            topic=TEST_DEMAND_TOPIC,
            message=message,
            key=message["station_id"]
        )

    finally:
        producer.close()
