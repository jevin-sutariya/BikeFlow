"""BikeFlow Kafka Topic Management.

Responsible for:
1. Defining Kafka topics for pipeline requests and agent events.
2. Defining separate topics for development testing.
3. Configuring topic partitions and replication factors.
4. Creating required topics and checking their availability.
"""

import os

from dotenv import load_dotenv
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

load_dotenv()

# Reads the Kafka broker address
BOOTSTRAP_SERVERS = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "127.0.0.1:29092")

# Defines the workflow communication topics
REQUEST_TOPIC = os.getenv("KAFKA_REQUEST_TOPIC", "bikeflow.pipeline.requests")

EVENT_TOPIC = os.getenv("KAFKA_EVENT_TOPIC", "bikeflow.agent.events")

RECOMMENDATION_TOPIC = os.getenv(
    "KAFKA_RECOMMENDATION_TOPIC", "bikeflow.recommendations"
)

# Defines the historical station activity topic
STATION_ACTIVITY_TOPIC = os.getenv(
    "KAFKA_STATION_ACTIVITY_TOPIC", "bikeflow.station.activity"
)

# Defines the development testing topics
TEST_DEMAND_TOPIC = "bikeflow.demand"
TEST_ANOMALY_TOPIC = "bikeflow.anomaly"
TEST_RECOMMENDATION_TOPIC = "bikeflow.recommendation"

# Defines the topic configuration
NUM_PARTITIONS = 3
REPLICATION_FACTOR = 1


def create_topics():
    # Establishes the Kafka admin connection
    admin_client = KafkaAdminClient(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        client_id="bikeflow-admin",
        request_timeout_ms=15000,
    )

    try:
        # Retrieves existing topics
        existing_topics = admin_client.list_topics()

        # Defines the required topics
        topic_names = [
            REQUEST_TOPIC,
            EVENT_TOPIC,
            RECOMMENDATION_TOPIC,
            STATION_ACTIVITY_TOPIC,
            TEST_DEMAND_TOPIC,
            TEST_ANOMALY_TOPIC,
            TEST_RECOMMENDATION_TOPIC,
        ]

        for topic_name in topic_names:
            # Skips topics that already exist
            if topic_name in existing_topics:
                print(f"Topic already exists: {topic_name}")
                continue

            # Configures the new topic
            topic = NewTopic(
                name=topic_name,
                num_partitions=NUM_PARTITIONS,
                replication_factor=REPLICATION_FACTOR,
            )

            try:
                # Creates the required topic
                admin_client.create_topics(new_topics=[topic], timeout_ms=10000)

                print(f"Created topic: {topic_name}")

            except TopicAlreadyExistsError:
                # Handles topics created by another process
                print(f"Topic already exists: {topic_name}")

        print("All required Kafka topics are available.")

    finally:
        # Closes the Kafka admin connection
        admin_client.close()


if __name__ == "__main__":
    create_topics()
