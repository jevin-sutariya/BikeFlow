"""Sequential Demand -> Anomaly -> Recommendation LangGraph workflow."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from langgraph.graph import END, START, StateGraph

from coordinator.agent_execution import (
    execute_anomaly_agent,
    execute_demand_agent,
    execute_recommendation_agent,
)
from coordinator.state import BikeFlowState

logger = logging.getLogger(__name__)
AgentRunner = Callable[..., dict[str, Any]]


def build_bikeflow_graph(
    event_publisher=None, agent_runners: Mapping[str, AgentRunner] | None = None
):
    """Build the workflow with explicit terminal failure routing."""
    runners = {
        "demand": execute_demand_agent,
        "anomaly": execute_anomaly_agent,
        "recommendation": execute_recommendation_agent,
    }
    if agent_runners:
        runners.update(agent_runners)

    def publish(event: dict[str, Any]) -> None:
        if event_publisher is not None:
            try:
                if event_publisher.publish(event) is False:
                    logger.warning("Could not publish %s", event["event_type"])
            except Exception:
                logger.exception("Could not publish %s", event["event_type"])

    def run_stage(state: BikeFlowState, stage: str, **kwargs: Any) -> dict[str, Any]:
        try:
            stage_args = {"pipeline_id": state["pipeline_id"], **kwargs}
            target_date = state.get("target_date")
            if target_date is not None:
                stage_args["target_date"] = target_date
            result = runners[stage](**stage_args)
            if not isinstance(result, dict) or not result.get("agent_run_id"):
                raise ValueError(f"{stage} agent returned no agent_run_id")
        except Exception as exc:
            logger.exception("Pipeline %s failed during %s", state["pipeline_id"], stage)
            return {
                "pipeline_status": "failed",
                "failed_stage": stage,
                "pipeline_error": str(exc)[:4000],
            }
        publish({
            "event_type": "agent.completed",
            "stage": stage,
            "pipeline_id": state["pipeline_id"],
            "agent_run_id": result["agent_run_id"],
            "result_summary": result,
        })
        return {f"{stage}_result": result}

    def demand_node(state: BikeFlowState) -> dict[str, Any]:
        pipeline_id = state.get("pipeline_id")
        if not isinstance(pipeline_id, str) or not pipeline_id.strip():
            raise ValueError("pipeline_id must be a non-empty string")
        target_date = state.get("target_date")
        if target_date is not None and not isinstance(target_date, date):
            raise ValueError("target_date must be a date")
        return run_stage(state, "demand")

    def anomaly_node(state: BikeFlowState) -> dict[str, Any]:
        return run_stage(state, "anomaly")

    def recommendation_node(state: BikeFlowState) -> dict[str, Any]:
        anomaly_run_id = (state.get("anomaly_result") or {}).get("agent_run_id")
        if not anomaly_run_id:
            return {
                "pipeline_status": "failed",
                "failed_stage": "recommendation",
                "pipeline_error": "Recommendation requires this pipeline's Anomaly run.",
            }
        return run_stage(state, "recommendation", anomaly_run_id=anomaly_run_id)

    def complete_node(state: BikeFlowState) -> dict[str, Any]:
        publish({
            "event_type": "pipeline.completed",
            "pipeline_id": state["pipeline_id"],
            "agent_run_ids": {
                "demand_run_id": state["demand_result"]["agent_run_id"],
                "anomaly_run_id": state["anomaly_result"]["agent_run_id"],
                "recommendation_run_id": state["recommendation_result"]["agent_run_id"],
            },
            "recommendations_created": state["recommendation_result"].get(
                "recommendations_created", 0
            ),
        })
        return {"pipeline_status": "completed"}

    def failure_node(state: BikeFlowState) -> dict[str, Any]:
        details = {
            "pipeline_id": state["pipeline_id"],
            "error": state["pipeline_error"],
        }
        publish({"event_type": "agent.failed", "stage": state["failed_stage"], **details})
        publish({
            "event_type": "pipeline.failed",
            "failed_stage": state["failed_stage"],
            **details,
        })
        return {"pipeline_status": "failed"}

    def route(state: BikeFlowState) -> str:
        return "failure" if state.get("pipeline_status") == "failed" else "continue"

    graph = StateGraph(BikeFlowState)
    graph.add_node("demand", demand_node)
    graph.add_node("anomaly", anomaly_node)
    graph.add_node("recommendation", recommendation_node)
    graph.add_node("complete", complete_node)
    graph.add_node("failure", failure_node)
    graph.add_edge(START, "demand")
    for stage, next_stage in (
        ("demand", "anomaly"),
        ("anomaly", "recommendation"),
        ("recommendation", "complete"),
    ):
        graph.add_conditional_edges(
            stage, route, {"continue": next_stage, "failure": "failure"}
        )
    graph.add_edge("complete", END)
    graph.add_edge("failure", END)
    return graph.compile()
