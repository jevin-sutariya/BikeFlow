
import os
import json

from dotenv import load_dotenv
from kafka import KafkaProducer

load_dotenv()

# Reads the Kafka broker address
BOOTSTRAP_SERVERS = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
)


class BikeFlowProducer:

    def __init__(self):
        # Establishes the Kafka producer connection
        self.producer = KafkaProducer(
            bootstrap_servers=BOOTSTRAP_SERVERS,
            client_id="bikeflow-producer",
            acks="all",
            retries=3
        )

    def publish(self, topic, message, key=None):
        # Serializes the message into bytes
        serialized_message = json.dumps(message).encode("utf-8")

        # Serializes the message key into bytes
        serialized_key = (
            str(key).encode("utf-8") if key is not None else None
        )

        # Publishes the message to the specified topic
        future = self.producer.send(
            topic,
            value=serialized_message,
            key=serialized_key
        )

        # Waits for the broker acknowledgement
        metadata = future.get(timeout=10)

        # Displays the published message details
        print(
            f"Published to {metadata.topic} | "
            f"Partition: {metadata.partition} | "
            f"Offset: {metadata.offset}"
        )

        return metadata

    def close(self):
        # Flushes pending messages and closes the connection
        self.producer.flush()
        self.producer.close()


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
            topic="bikeflow.demand",
            message=message,
            key=message["station_id"]
        )

    finally:
        producer.close()
