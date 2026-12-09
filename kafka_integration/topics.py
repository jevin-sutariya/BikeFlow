
import os

from dotenv import load_dotenv
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

load_dotenv()

# Reads the Kafka broker address
BOOTSTRAP_SERVERS = os.getenv(
    "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
)

# Defines the actual agent communication topics
DEMAND_TOPIC = "bikeflow.agents.demand"
ANOMALY_TOPIC = "bikeflow.agents.anomaly"
RECOMMENDATION_TOPIC = "bikeflow.agents.recommendation"

# Defines the development testing topics
TEST_DEMAND_TOPIC = "bikeflow.demand"
TEST_ANOMALY_TOPIC = "bikeflow.anomaly"
TEST_RECOMMENDATION_TOPIC = "bikeflow.recommendation"

# Defines the topic configuration
NUM_PARTITIONS = 3
REPLICATION_FACTOR = 1


def create_topics():
    # Connects to the Kafka broker
    admin_client = KafkaAdminClient(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        client_id="bikeflow-admin"
    )

    try:
        # Retrieves existing topics
        existing_topics = admin_client.list_topics()

        # Defines the required topics
        topic_names = [
            DEMAND_TOPIC,
            ANOMALY_TOPIC,
            RECOMMENDATION_TOPIC,
            TEST_DEMAND_TOPIC,
            TEST_ANOMALY_TOPIC,
            TEST_RECOMMENDATION_TOPIC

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
                replication_factor=REPLICATION_FACTOR
            )

            # Creates the topic
            try:
                admin_client.create_topics(
                    new_topics=[topic]
                )
                print(f"Created topic: {topic_name}")

            except TopicAlreadyExistsError:
                print(f"Topic already exists: {topic_name}")

    finally:
        # Closes the broker connection
        admin_client.close()


if __name__ == "__main__":
    create_topics()
