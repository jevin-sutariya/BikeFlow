"""BikeFlow Kafka Consumer.

Responsible for:
1. Establishing a connection to the Kafka broker.
2. Subscribing to the specified Kafka topics.
3. Receiving and deserializing incoming messages.
4. Configuring the consumer polling interval.
5. Managing consumer group offsets.
6. Committing offsets after successful message processing.
7. Closing the consumer connection.
"""

import json
import os

from kafka import KafkaConsumer, TopicPartition
from kafka.structs import OffsetAndMetadata

from kafka_integration.topics import (
    BOOTSTRAP_SERVERS,
    TEST_DEMAND_TOPIC,
    TEST_ANOMALY_TOPIC
)


class BikeFlowConsumer:

    def __init__(self, topics, group_id):
        # Establishes the Kafka consumer connection
        self.consumer = KafkaConsumer(
            bootstrap_servers=BOOTSTRAP_SERVERS,
            group_id=group_id,
            auto_offset_reset="earliest",
            enable_auto_commit=False,
            allow_auto_create_topics=False,
            max_poll_interval_ms=int(
                os.getenv("KAFKA_MAX_POLL_INTERVAL_MS", "300000")
            )
        )

        # Subscribes to the specified topics
        self.consumer.subscribe(topics=topics)

    def consume(self):
        # Receives messages from the subscribed topics
        while True:
            records = self.consumer.poll(
                timeout_ms=1000,
                max_records=1
            )

            # Processes messages from assigned partitions
            for partition_records in records.values():
                for record in partition_records:

                    # Deserializes the message
                    message = json.loads(
                        record.value.decode("utf-8")
                    )

                    # Returns the message and its metadata
                    yield record, message

    def commit(self, record):
        # Identifies the processed message partition
        partition = TopicPartition(
            record.topic,
            record.partition
        )

        # Defines the next offset to consume
        offsets = {
            partition: OffsetAndMetadata(
                record.offset + 1,
                "",
                -1
            )
        }

        # Commits the offset after successful processing
        self.consumer.commit(offsets=offsets)

    def close(self):
        # Closes the consumer connection
        self.consumer.close()


if __name__ == "__main__":

    consumer = BikeFlowConsumer(
        topics=[
            TEST_DEMAND_TOPIC,
            TEST_ANOMALY_TOPIC
        ],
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
            consumer.commit(record)

    except KeyboardInterrupt:
        print("\nConsumer stopped.")

    finally:
        consumer.close()
