"""Workflow Orchestration (Phase 8).

Coordinates all agents using event-driven Kafka messaging:
- Synchronous DAG orchestration with async Kafka events
- Each agent publishes results to Kafka
- Next agent consumes results and triggers execution
- Simple message schema (JSON + MessageType enum)
- Clear data flow: Demand → Anomaly → Recommendation → Routing

Main classes:
- WorkflowGraph: DAG structure
- EventDrivenAgent: Base class for Kafka-aware agents
- KafkaProducer/Consumer: Simple wrappers
- Message: Standard message format

Usage:
    # Create agents
    demand = DemandAgent(bootstrap_servers=["localhost:9092"])
    anomaly = AnomalyAgent(bootstrap_servers=["localhost:9092"])
    recommendation = RecommendationAgent(bootstrap_servers=["localhost:9092"])
    routing = RoutingAgent(bootstrap_servers=["localhost:9092"])

    # Start consumers
    anomaly.start_listening()  # Wait for demand results
    recommendation.start_listening()  # Wait for anomaly results
    routing.start_listening()  # Wait for recommendation results

    # Trigger workflow
    demand.process(run_id="run_001")  # Publishes to Kafka
    # anomaly automatically triggered when it receives demand results
    # recommendation automatically triggered when it receives anomaly results
    # routing automatically triggered when it receives recommendation results
"""

from agents.workflow.orchestration import (
    WorkflowGraph,
    WorkflowNode,
    WorkflowState,
    NodeType,
    WorkflowInput,
    WorkflowOutput,
    BikeFlowWorkflow,
    create_bikeflow_workflow,
)
from agents.workflow.kafka_integration import (
    Message,
    MessageType,
    KafkaProducer,
    KafkaConsumer,
    EventDrivenAgent,
    DemandAgent,
    AnomalyAgent,
    RecommendationAgent,
    RoutingAgent,
)

__all__ = [
    "WorkflowGraph",
    "WorkflowNode",
    "WorkflowState",
    "NodeType",
    "WorkflowInput",
    "WorkflowOutput",
    "BikeFlowWorkflow",
    "create_bikeflow_workflow",
    "Message",
    "MessageType",
    "KafkaProducer",
    "KafkaConsumer",
    "EventDrivenAgent",
    "DemandAgent",
    "AnomalyAgent",
    "RecommendationAgent",
    "RoutingAgent",
]
