
"""Unit tests for BikeFlow Kafka integration."""

import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

from kafka import TopicPartition

from kafka_integration import topics
from kafka_integration.events import create_event, create_pipeline_request
from kafka_integration.producer import BikeFlowProducer
from kafka_integration.consumer import BikeFlowConsumer
from kafka_integration.agent_publisher import KafkaEventPublisher


class KafkaTests(unittest.TestCase):

    def test_topic_creation_and_configuration(self):
        with patch("kafka_integration.topics.KafkaAdminClient") as admin:
            client = admin.return_value
            client.list_topics.return_value = [topics.REQUEST_TOPIC]

            topics.create_topics()

            created = [
                call.kwargs["new_topics"][0]
                for call in client.create_topics.call_args_list
            ]

            self.assertEqual({topic.name for topic in created}, {
                topics.EVENT_TOPIC,
                topics.RECOMMENDATION_TOPIC,
                topics.TEST_DEMAND_TOPIC,
                topics.TEST_ANOMALY_TOPIC,
                topics.TEST_RECOMMENDATION_TOPIC,
            })

            for topic in created:
                self.assertEqual(topic.num_partitions, 3)
                self.assertEqual(topic.replication_factor, 1)

            client.close.assert_called_once()

    def test_pipeline_request_creation(self):
        request = create_pipeline_request("pipeline-1")

        self.assertEqual(request["pipeline_id"], "pipeline-1")
        self.assertEqual(request["event_type"], "pipeline.requested")
        self.assertEqual(
            request["workflow"], "demand_anomaly_recommendation"
        )
        self.assertEqual(
            datetime.fromisoformat(request["requested_at"]).tzinfo,
            timezone.utc,
        )

    def test_event_creation_and_serialization(self):
        run_id = uuid4()

        event = create_event({
            "event_type": "agent.completed",
            "pipeline_id": "pipeline-1",
            "agent_run_id": run_id,
        })

        self.assertEqual(event["schema_version"], 1)
        self.assertEqual(event["event_type"], "agent.completed")
        self.assertEqual(event["pipeline_id"], "pipeline-1")
        self.assertEqual(event["agent_run_id"], str(run_id))

        UUID(event["event_id"])

        self.assertEqual(
            datetime.fromisoformat(event["emitted_at"]).tzinfo,
            timezone.utc,
        )

    def test_producer_publishes_serialized_message(self):
        with patch("kafka_integration.producer.KafkaProducer") as kafka:
            client = kafka.return_value
            metadata = SimpleNamespace(
                topic=topics.REQUEST_TOPIC, partition=1, offset=10
            )
            client.send.return_value.get.return_value = metadata

            producer = BikeFlowProducer()
            message = {"execution_id": "execution-1"}

            result = producer.publish(
                topics.REQUEST_TOPIC, message, key="execution-1"
            )

            self.assertEqual(kafka.call_args.kwargs["acks"], "all")
            self.assertTrue(kafka.call_args.kwargs["enable_idempotence"])

            client.send.assert_called_once_with(
                topic=topics.REQUEST_TOPIC,
                value=json.dumps(message).encode("utf-8"),
                key=b"execution-1",
            )
            client.send.return_value.get.assert_called_once_with(timeout=20)
            self.assertEqual(result, metadata)

    def test_consumer_receives_and_commits_message(self):
        with patch("kafka_integration.consumer.KafkaConsumer") as kafka:
            client = kafka.return_value
            message = {"execution_id": "execution-1"}
            partition = TopicPartition(topics.REQUEST_TOPIC, 1)

            record = SimpleNamespace(
                topic=topics.REQUEST_TOPIC,
                partition=1,
                offset=10,
                value=json.dumps(message).encode("utf-8"),
            )

            client.poll.return_value = {partition: [record]}

            consumer = BikeFlowConsumer(
                [topics.REQUEST_TOPIC], "bikeflow-test"
            )

            received_record, received_message = next(consumer.consume())

            self.assertEqual(received_record, record)
            self.assertEqual(received_message, message)
            self.assertFalse(kafka.call_args.kwargs["enable_auto_commit"])
            client.commit.assert_not_called()

            consumer.commit(received_record)

            offsets = client.commit.call_args.kwargs["offsets"]
            self.assertEqual(offsets[partition].offset, 11)

            consumer.close()
            client.close.assert_called_once()

    def test_publisher_routes_workflow_and_lifecycle_events(self):
        with patch(
            "kafka_integration.agent_publisher.BikeFlowProducer"
        ) as producer:
            publisher = KafkaEventPublisher()

            request = {
                "event_type": "agent_execution.requested",
                "execution_id": "execution-1",
            }

            self.assertTrue(publisher.publish_request(request))

            producer.return_value.publish.assert_called_once_with(
                topic=topics.REQUEST_TOPIC,
                message=request,
                key="execution-1",
            )

            self.assertTrue(publisher.publish({
                "event_type": "agent.completed",
                "pipeline_id": "pipeline-1",
            }))

            published = producer.return_value.publish.call_args.kwargs

            self.assertEqual(published["topic"], topics.EVENT_TOPIC)
            self.assertEqual(published["key"], "pipeline-1")
            self.assertEqual(
                published["message"]["event_type"], "agent.completed"
            )

    def test_publisher_routes_recommendation_event(self):
        with patch(
            "kafka_integration.agent_publisher.BikeFlowProducer"
        ) as producer:
            publisher = KafkaEventPublisher()
            event_id = str(uuid4())

            recommendation = {
                "recommendation_id": 17,
                "source_station_id": "S1",
                "target_station_id": "T1",
                "suggested_bike_count": 6,
            }

            self.assertTrue(publisher.publish_recommendation(
                recommendation, "pipeline-1", "run-1",
                event_id=event_id,
            ))

            published = producer.return_value.publish.call_args.kwargs
            message = published["message"]

            self.assertEqual(published["topic"], topics.RECOMMENDATION_TOPIC)
            self.assertEqual(published["key"], "17")
            self.assertEqual(message["event_type"], "recommendation.generated")
            self.assertEqual(message["event_id"], event_id)
            self.assertEqual(message["recommendation"], recommendation)

    def test_publisher_handles_delivery_failure(self):
        with patch(
            "kafka_integration.agent_publisher.BikeFlowProducer"
        ) as producer:
            publisher = KafkaEventPublisher()
            producer.return_value.publish.side_effect = RuntimeError(
                "Kafka unavailable"
            )

            with self.assertLogs(
                "kafka_integration.agent_publisher", level="ERROR"
            ):
                self.assertFalse(publisher.publish({
                    "event_type": "agent.completed"
                }))
                self.assertFalse(publisher.publish_request({
                    "execution_id": "execution-1"
                }))
                self.assertFalse(publisher.publish_recommendation(
                    {"recommendation_id": 17}, "pipeline-1", "run-1"
                ))


if __name__ == "__main__":
    unittest.main()
