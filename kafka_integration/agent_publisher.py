"""BikeFlow Agent Event Publisher.

Responsible for:
1. Creating standardized agent and pipeline lifecycle events.
2. Publishing events to the configured Kafka event topic.
3. Using pipeline identifiers or agent run identifiers as message keys.
4. Handling event publication failures.
5. Managing the producer connection.
"""

import logging

from kafka_integration.events import create_event
from kafka_integration.producer import BikeFlowProducer
from kafka_integration.topics import EVENT_TOPIC, RECOMMENDATION_TOPIC, REQUEST_TOPIC

logger = logging.getLogger(__name__)


class KafkaEventPublisher:

    def __init__(self):
        # Defines the lifecycle event topic
        self.topic = EVENT_TOPIC

        # Establishes the producer connection
        self.producer = BikeFlowProducer()

    def publish(self, event):
        try:
            # Creates a standardized lifecycle event
            event_data = create_event(event)

            # Determines the message partition key
            key = str(
                event_data.get("pipeline_id")
                or event_data.get("agent_run_id")
                or "bikeflow"
            )

            # Publishes the lifecycle event
            self.producer.publish(topic=self.topic, message=event_data, key=key)

            return True

        except Exception:
            # Records publication failures without interrupting agent execution
            logger.exception("Could not publish BikeFlow Kafka event")

            return False

    def publish_request(self, request):
        try:
            self.producer.publish(
                topic=REQUEST_TOPIC,
                message=request,
                key=request["execution_id"],
            )
            return True
        except Exception:
            logger.exception("Could not publish workflow request")
            return False

    def publish_recommendation(
        self, recommendation, pipeline_id, agent_run_id, *, event_id=None
    ):
        try:
            # Creates a standardized recommendation event
            event = {
                "event_type": "recommendation.generated",
                "pipeline_id": pipeline_id,
                "agent_run_id": agent_run_id,
                "recommendation": recommendation,
            }
            if event_id is not None:
                event["event_id"] = event_id
            event_data = create_event(event)

            # Uses recommendation ID as the Kafka message key
            key = str(recommendation["recommendation_id"])

            # Publishes the recommendation to its dedicated topic
            self.producer.publish(
                topic=RECOMMENDATION_TOPIC, message=event_data, key=key
            )

            return True

        except Exception:
            logger.exception("Could not publish recommendation to Kafka")

            return False

    def close(self):
        # Flushes pending producer messages
        self.producer.close()
