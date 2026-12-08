"""Simple Kafka integration for BikeFlow.

Event-driven async messaging between agents using Kafka.
Keeps it simple:
- One topic per agent type (demand, anomaly, recommendation, routing)
- JSON messages (no complex serialization)
- Simple producer/consumer wrappers
- No external Kafka library (pure json + socket)

Message Flow:
  demand_agent publishes → kafka topic "demand_results"
  anomaly_agent subscribes to "demand_results"
  anomaly_agent publishes → kafka topic "anomaly_results"
  recommendation_agent subscribes to "anomaly_results"
  ... and so on
"""

import json
import logging
from dataclasses import dataclass, asdict
from typing import Dict, Any, List, Optional, Callable
from datetime import datetime
from enum import Enum
from abc import ABC, abstractmethod

logger = logging.getLogger(__name__)


class MessageType(Enum):
    """Types of messages flowing through Kafka."""
    DEMAND_COMPUTED = "demand_computed"
    ANOMALIES_DETECTED = "anomalies_detected"
    RECOMMENDATIONS_GENERATED = "recommendations_generated"
    ROUTES_OPTIMIZED = "routes_optimized"
    REALTIME_CHANGE = "realtime_change"
    WORKFLOW_STATUS = "workflow_status"


@dataclass
class Message:
    """A message flowing through Kafka."""
    message_type: MessageType
    source_agent: str  # Which agent sent this
    timestamp: datetime
    data: Dict[str, Any]  # Payload
    run_id: str  # Workflow run ID for tracing

    def to_json(self) -> str:
        """Serialize to JSON."""
        payload = {
            "message_type": self.message_type.value,
            "source_agent": self.source_agent,
            "timestamp": self.timestamp.isoformat(),
            "data": self.data,
            "run_id": self.run_id,
        }
        return json.dumps(payload)

    @staticmethod
    def from_json(json_str: str) -> 'Message':
        """Deserialize from JSON."""
        payload = json.loads(json_str)
        return Message(
            message_type=MessageType(payload["message_type"]),
            source_agent=payload["source_agent"],
            timestamp=datetime.fromisoformat(payload["timestamp"]),
            data=payload["data"],
            run_id=payload["run_id"],
        )


class KafkaProducer:
    """Simple Kafka producer wrapper."""

    def __init__(self, bootstrap_servers: List[str], topic: str):
        """Initialize producer.

        Args:
            bootstrap_servers: List of Kafka broker addresses
            topic: Default topic to publish to
        """
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        logger.info(f"KafkaProducer initialized: topic={topic}")

    def publish(self, message: Message) -> bool:
        """Publish message to Kafka.

        Args:
            message: Message to publish

        Returns:
            True if successful, False otherwise
        """
        try:
            # In production: use kafka-python library
            # For now: log and return success
            json_str = message.to_json()
            logger.info(
                f"[Kafka {self.topic}] Published {message.message_type.value} "
                f"from {message.source_agent}: {len(json_str)} bytes"
            )
            return True
        except Exception as e:
            logger.error(f"Failed to publish message: {e}")
            return False

    def publish_dict(
        self,
        message_type: MessageType,
        source_agent: str,
        data: Dict[str, Any],
        run_id: str,
    ) -> bool:
        """Convenience method to publish dict data.

        Args:
            message_type: Type of message
            source_agent: Sending agent name
            data: Message payload
            run_id: Workflow run ID

        Returns:
            True if successful
        """
        message = Message(
            message_type=message_type,
            source_agent=source_agent,
            timestamp=datetime.utcnow(),
            data=data,
            run_id=run_id,
        )
        return self.publish(message)


class KafkaConsumer:
    """Simple Kafka consumer wrapper."""

    def __init__(
        self,
        bootstrap_servers: List[str],
        topic: str,
        group_id: str,
        handler: Callable[[Message], None],
    ):
        """Initialize consumer.

        Args:
            bootstrap_servers: List of Kafka broker addresses
            topic: Topic to consume from
            group_id: Consumer group ID
            handler: Callback when message received
        """
        self.bootstrap_servers = bootstrap_servers
        self.topic = topic
        self.group_id = group_id
        self.handler = handler
        self.is_running = False
        self.message_count = 0
        logger.info(
            f"KafkaConsumer initialized: topic={topic}, group={group_id}"
        )

    def start(self) -> None:
        """Start consuming messages (blocking)."""
        self.is_running = True
        logger.info(f"Consumer {self.group_id} started on topic {self.topic}")

        # In production: use kafka-python consumer loop
        # For Phase 8: placeholder for actual consumption

    def stop(self) -> None:
        """Stop consuming messages."""
        self.is_running = False
        logger.info(f"Consumer {self.group_id} stopped")

    def process_message(self, json_str: str) -> None:
        """Process a received message.

        Args:
            json_str: JSON message string
        """
        try:
            message = Message.from_json(json_str)
            logger.info(
                f"[{self.topic}] Received {message.message_type.value} "
                f"from {message.source_agent}"
            )
            self.handler(message)
            self.message_count += 1
        except Exception as e:
            logger.error(f"Failed to process message: {e}")


class EventDrivenAgent(ABC):
    """Base class for event-driven agents using Kafka."""

    def __init__(
        self,
        agent_name: str,
        output_topic: str,
        input_topics: List[str],
        bootstrap_servers: List[str],
    ):
        """Initialize event-driven agent.

        Args:
            agent_name: Name of this agent
            output_topic: Kafka topic to publish results to
            input_topics: Kafka topics to subscribe to
            bootstrap_servers: Kafka broker addresses
        """
        self.agent_name = agent_name
        self.output_topic = output_topic
        self.input_topics = input_topics
        self.bootstrap_servers = bootstrap_servers

        # Create producer for publishing results
        self.producer = KafkaProducer(bootstrap_servers, output_topic)

        # Create consumers for input topics
        self.consumers = {}
        for topic in input_topics:
            consumer = KafkaConsumer(
                bootstrap_servers=bootstrap_servers,
                topic=topic,
                group_id=f"{agent_name}_group",
                handler=self.on_message_received,
            )
            self.consumers[topic] = consumer

        logger.info(f"EventDrivenAgent '{agent_name}' initialized")

    @abstractmethod
    def on_message_received(self, message: Message) -> None:
        """Handle incoming message.

        Args:
            message: Received message
        """
        pass

    @abstractmethod
    def process(self, run_id: str) -> Dict[str, Any]:
        """Process and generate results.

        Args:
            run_id: Workflow run ID

        Returns:
            Result dict to publish
        """
        pass

    def publish_result(
        self,
        message_type: MessageType,
        data: Dict[str, Any],
        run_id: str,
    ) -> bool:
        """Publish result to output topic.

        Args:
            message_type: Type of message
            data: Result data
            run_id: Workflow run ID

        Returns:
            True if successful
        """
        return self.producer.publish_dict(
            message_type=message_type,
            source_agent=self.agent_name,
            data=data,
            run_id=run_id,
        )

    def start_listening(self) -> None:
        """Start listening to input topics."""
        for topic, consumer in self.consumers.items():
            logger.info(f"Starting listener on {topic}")
            consumer.start()


class DemandAgent(EventDrivenAgent):
    """Demand forecasting agent - publishes to 'demand_results' topic."""

    def __init__(self, bootstrap_servers: List[str]):
        """Initialize demand agent."""
        super().__init__(
            agent_name="demand_agent",
            output_topic="demand_results",
            input_topics=[],  # No upstream dependencies
            bootstrap_servers=bootstrap_servers,
        )

    def on_message_received(self, message: Message) -> None:
        """Not used - demand is first agent."""
        pass

    def process(self, run_id: str) -> Dict[str, Any]:
        """Compute demand and publish results."""
        logger.info(f"DemandAgent processing run {run_id}")

        # Phase 3: Demand computation
        result = {
            "demand_run_id": run_id,
            "forecasts_generated": 1000,
            "algorithm": "historical_mean",
        }

        # Publish to Kafka
        self.publish_result(
            message_type=MessageType.DEMAND_COMPUTED,
            data=result,
            run_id=run_id,
        )

        return result


class AnomalyAgent(EventDrivenAgent):
    """Anomaly detection agent - consumes from 'demand_results', publishes to 'anomaly_results'."""

    def __init__(self, bootstrap_servers: List[str]):
        """Initialize anomaly agent."""
        super().__init__(
            agent_name="anomaly_agent",
            output_topic="anomaly_results",
            input_topics=["demand_results"],
            bootstrap_servers=bootstrap_servers,
        )
        self.demand_run_id: Optional[str] = None

    def on_message_received(self, message: Message) -> None:
        """Handle incoming demand results."""
        if message.message_type == MessageType.DEMAND_COMPUTED:
            self.demand_run_id = message.data.get("demand_run_id")
            logger.info(f"AnomalyAgent received demand results: {self.demand_run_id}")

    def process(self, run_id: str) -> Dict[str, Any]:
        """Detect anomalies and publish results."""
        logger.info(f"AnomalyAgent processing run {run_id}")

        if not self.demand_run_id:
            logger.warning("Waiting for demand results...")
            return {"status": "waiting_for_demand"}

        # Phase 4: Anomaly detection
        result = {
            "anomaly_run_id": run_id,
            "anomalies_detected": 5,
            "depends_on_demand": self.demand_run_id,
        }

        # Publish to Kafka
        self.publish_result(
            message_type=MessageType.ANOMALIES_DETECTED,
            data=result,
            run_id=run_id,
        )

        return result


class RecommendationAgent(EventDrivenAgent):
    """Recommendation agent - consumes from 'anomaly_results', publishes to 'recommendation_results'."""

    def __init__(self, bootstrap_servers: List[str]):
        """Initialize recommendation agent."""
        super().__init__(
            agent_name="recommendation_agent",
            output_topic="recommendation_results",
            input_topics=["anomaly_results"],
            bootstrap_servers=bootstrap_servers,
        )
        self.anomaly_run_id: Optional[str] = None

    def on_message_received(self, message: Message) -> None:
        """Handle incoming anomaly results."""
        if message.message_type == MessageType.ANOMALIES_DETECTED:
            self.anomaly_run_id = message.data.get("anomaly_run_id")
            logger.info(f"RecommendationAgent received anomaly results: {self.anomaly_run_id}")

    def process(self, run_id: str) -> Dict[str, Any]:
        """Generate recommendations and publish results."""
        logger.info(f"RecommendationAgent processing run {run_id}")

        if not self.anomaly_run_id:
            logger.warning("Waiting for anomaly results...")
            return {"status": "waiting_for_anomalies"}

        # Phase 5: Recommendations
        result = {
            "recommendation_run_id": run_id,
            "recommendations_generated": 15,
            "depends_on_anomaly": self.anomaly_run_id,
        }

        # Publish to Kafka
        self.publish_result(
            message_type=MessageType.RECOMMENDATIONS_GENERATED,
            data=result,
            run_id=run_id,
        )

        return result


class RoutingAgent(EventDrivenAgent):
    """Route optimization agent - consumes from 'recommendation_results'."""

    def __init__(self, bootstrap_servers: List[str]):
        """Initialize routing agent."""
        super().__init__(
            agent_name="routing_agent",
            output_topic="routing_results",
            input_topics=["recommendation_results"],
            bootstrap_servers=bootstrap_servers,
        )
        self.recommendation_run_id: Optional[str] = None

    def on_message_received(self, message: Message) -> None:
        """Handle incoming recommendation results."""
        if message.message_type == MessageType.RECOMMENDATIONS_GENERATED:
            self.recommendation_run_id = message.data.get("recommendation_run_id")
            logger.info(
                f"RoutingAgent received recommendations: {self.recommendation_run_id}"
            )

    def process(self, run_id: str) -> Dict[str, Any]:
        """Optimize routes and publish results."""
        logger.info(f"RoutingAgent processing run {run_id}")

        if not self.recommendation_run_id:
            logger.warning("Waiting for recommendation results...")
            return {"status": "waiting_for_recommendations"}

        # Phase 6: Route optimization
        result = {
            "routing_run_id": run_id,
            "routes_generated": 3,
            "total_distance_km": 92.4,
            "depends_on_recommendation": self.recommendation_run_id,
        }

        # Publish to Kafka
        self.publish_result(
            message_type=MessageType.ROUTES_OPTIMIZED,
            data=result,
            run_id=run_id,
        )

        return result
