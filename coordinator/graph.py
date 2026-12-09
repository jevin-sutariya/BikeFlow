"""Sequential Demand -> Anomaly -> Recommendation LangGraph workflow."""

from __future__ import annotations

import logging
from typing import Any

from langgraph.graph import END, START, StateGraph

from coordinator.agent_execution import (
    execute_anomaly_agent,
    execute_demand_agent,
    execute_recommendation_agent,
)
from coordinator.state import BikeFlowState

logger = logging.getLogger(__name__)


def build_bikeflow_graph(event_publisher=None):
    """Build a deterministic graph; Kafka carries requests and stage events."""

    def demand_node(state: BikeFlowState) -> dict[str, Any]:
        result = execute_demand_agent()
        if event_publisher:
            event_publisher.publish({
                "event_type": "agent.completed",
                "stage": "demand",
                "pipeline_id": state.get("pipeline_id"),
                "agent_run_id": result.get("agent_run_id"),
                "result_summary": result,
            })
        return {"demand_result": result}

    def anomaly_node(state: BikeFlowState) -> dict[str, Any]:
        result = execute_anomaly_agent()
        if event_publisher:
            event_publisher.publish({
                "event_type": "agent.completed",
                "stage": "anomaly",
                "pipeline_id": state.get("pipeline_id"),
                "agent_run_id": result.get("agent_run_id"),
                "result_summary": result,
            })
        return {"anomaly_result": result}

    def recommendation_node(state: BikeFlowState) -> dict[str, Any]:
        result = execute_recommendation_agent()
        if event_publisher:
            event_publisher.publish({
                "event_type": "agent.completed",
                "stage": "recommendation",
                "pipeline_id": state.get("pipeline_id"),
                "agent_run_id": result.get("agent_run_id"),
                "result_summary": result,
            })
        return {"recommendation_result": result}

    def complete_node(state: BikeFlowState) -> dict[str, Any]:
        summary = {
            "demand_run_id": (state.get("demand_result") or {}).get("agent_run_id"),
            "anomaly_run_id": (state.get("anomaly_result") or {}).get("agent_run_id"),
            "recommendation_run_id": (state.get("recommendation_result") or {}).get("agent_run_id"),
        }
        if event_publisher:
            event_publisher.publish({
                "event_type": "pipeline.completed",
                "pipeline_id": state.get("pipeline_id"),
                "agent_run_ids": summary,
                "recommendations_created": (
                    (state.get("recommendation_result") or {}).get(
                        "recommendations_created", 0
                    )
                ),
            })
        return {"pipeline_status": "completed"}

    graph = StateGraph(BikeFlowState)
    graph.add_node("demand", demand_node)
    graph.add_node("anomaly", anomaly_node)
    graph.add_node("recommendation", recommendation_node)
    graph.add_node("complete", complete_node)

    graph.add_edge(START, "demand")
    graph.add_edge("demand", "anomaly")
    graph.add_edge("anomaly", "recommendation")
    graph.add_edge("recommendation", "complete")
    graph.add_edge("complete", END)

    return graph.compile()
