
import os
import json

from dotenv import load_dotenv
from kafka import KafkaConsumer

load_dotenv()

# Reads the Kafka broker address
BOOTSTRAP_SERVERS = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
)


class BikeFlowConsumer:

    def __init__(self, topics, group_id):
        # Establishes the Kafka consumer connection
        self.consumer = KafkaConsumer(
            *topics,
            bootstrap_servers=BOOTSTRAP_SERVERS,
            group_id=group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=False
        )

    def consume(self):
        # Receives messages from the subscribed topics
        for record in self.consumer:

            # Deserializes the message
            message = json.loads(
                record.value.decode("utf-8")
            )

            # Returns the message and its metadata
            yield record, message

    def commit(self):
        # Saves the consumer group's processing progress
        self.consumer.commit()

    def close(self):
        # Closes the consumer connection
        self.consumer.close()


if __name__ == "__main__":

    consumer = BikeFlowConsumer(
        topics=["bikeflow.demand", "bikeflow.anomaly"],
        group_id="bikeflow-test-consumer"
    )

    print("Waiting for BikeFlow messages...")

    try:
        # Processes incoming messages
        for record, message in consumer.consume():

            print(
                f"Received from {record.topic} | "
                f"Partition: {record.partition} | "
                f"Offset: {record.offset}"
            )

            print(json.dumps(message, indent=4))

            # Commits the offset after processing
            consumer.commit()

    except KeyboardInterrupt:
        print("\nConsumer stopped.")

    finally:
        consumer.close()
