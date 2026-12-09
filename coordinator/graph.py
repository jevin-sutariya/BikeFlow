"""LangGraph workflow coordinating Demand, Anomaly, and Recommendation."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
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
    event_publisher=None,
    agent_runners: Mapping[str, AgentRunner] | None = None,
):
    """Compile the ordered workflow with explicit terminal failure routing."""
    runners = {
        "demand": execute_demand_agent,
        "anomaly": execute_anomaly_agent,
        "recommendation": execute_recommendation_agent,
    }
    if agent_runners:
        runners.update(agent_runners)

    def publish_event(event: dict[str, Any]) -> None:
        if event_publisher is None:
            return
        try:
            if event_publisher.publish(event) is False:
                logger.warning(
                    "Lifecycle event could not be published: %s",
                    event["event_type"],
                )
        except Exception:
            logger.exception(
                "Lifecycle event publisher raised for %s",
                event["event_type"],
            )

    def pipeline_started(state: BikeFlowState) -> dict[str, Any]:
        publish_event(
            {
                "event_type": "pipeline.started",
                "pipeline_id": state["pipeline_id"],
                "requested_at": state.get("requested_at"),
            }
        )
        return {"pipeline_status": "running"}

    def run_stage(
        state: BikeFlowState,
        *,
        stage: str,
        result_key: str,
        runner: AgentRunner,
        runner_kwargs: dict[str, Any],
    ) -> dict[str, Any]:
        publish_event(
            {
                "event_type": "agent.started",
                "stage": stage,
                "pipeline_id": state["pipeline_id"],
            }
        )
        try:
            result = runner(**runner_kwargs)
            if not isinstance(result, dict):
                raise TypeError(f"{stage} agent must return a dictionary")
            run_id = result.get("agent_run_id")
            if not run_id:
                raise ValueError(f"{stage} agent returned no agent_run_id")
        except Exception as exc:
            logger.exception(
                "Pipeline %s failed during %s",
                state["pipeline_id"],
                stage,
            )
            return {
                "pipeline_status": "failed",
                "failed_stage": stage,
                "pipeline_error": str(exc)[:4000],
            }

        publish_event(
            {
                "event_type": "agent.completed",
                "stage": stage,
                "pipeline_id": state["pipeline_id"],
                "agent_run_id": run_id,
                "result_summary": result,
            }
        )
        return {result_key: result}

    def demand_node(state: BikeFlowState) -> dict[str, Any]:
        return run_stage(
            state,
            stage="demand",
            result_key="demand_result",
            runner=runners["demand"],
            runner_kwargs={"pipeline_id": state["pipeline_id"]},
        )

    def anomaly_node(state: BikeFlowState) -> dict[str, Any]:
        return run_stage(
            state,
            stage="anomaly",
            result_key="anomaly_result",
            runner=runners["anomaly"],
            runner_kwargs={"pipeline_id": state["pipeline_id"]},
        )

    def recommendation_node(state: BikeFlowState) -> dict[str, Any]:
        anomaly_result = state.get("anomaly_result") or {}
        anomaly_run_id = anomaly_result.get("agent_run_id")

        if not anomaly_run_id:
            return {
                "pipeline_status": "failed",
                "failed_stage": "recommendation",
                "pipeline_error": (
                    "Recommendation requires the Anomaly run from this pipeline."
                ),
            }

        # Executes the Recommendation Agent and stores its result.
        # The PostgreSQL transaction is committed before this returns.
        stage_result = run_stage(
            state,
            stage="recommendation",
            result_key="recommendation_result",
            runner=runners["recommendation"],
            runner_kwargs={
                "pipeline_id": state["pipeline_id"],
                "anomaly_run_id": anomaly_run_id,
            },
        )

        # Stop if the Recommendation Agent failed.
        if stage_result.get("pipeline_status") == "failed":
            return stage_result

        recommendation_result = stage_result["recommendation_result"]
        recommendations = recommendation_result.get("generated_recommendations", [])

        published = 0
        failed = 0

        # Publish each recommendation to the dedicated Kafka topic.
        if event_publisher is not None:
            for recommendation in recommendations:
                try:
                    success = event_publisher.publish_recommendation(
                        recommendation=recommendation,
                        pipeline_id=state["pipeline_id"],
                        agent_run_id=recommendation_result["agent_run_id"],
                    )

                    if success:
                        published += 1
                    else:
                        failed += 1

                except Exception:
                    logger.exception(
                        "Failed to publish recommendation %s",
                        recommendation.get("recommendation_id"),
                    )
                    failed += 1

        # Track Kafka publishing results alongside the agent result.
        recommendation_result["recommendations_published"] = published
        recommendation_result["recommendation_publish_failures"] = failed

        if failed:
            logger.warning(
                "Pipeline %s: %s recommendations published, %s failed",
                state["pipeline_id"],
                published,
                failed,
            )

        return stage_result

    def complete_node(state: BikeFlowState) -> dict[str, Any]:
        recommendation_result = state.get("recommendation_result") or {}
        publish_event(
            {
                "event_type": "pipeline.completed",
                "pipeline_id": state["pipeline_id"],
                "agent_run_ids": {
                    "demand": (state.get("demand_result") or {}).get("agent_run_id"),
                    "anomaly": (state.get("anomaly_result") or {}).get("agent_run_id"),
                    "recommendation": recommendation_result.get("agent_run_id"),
                },
                "recommendations_created": recommendation_result.get(
                    "recommendations_created", 0
                ),
            }
        )
        return {"pipeline_status": "completed"}

    def failure_node(state: BikeFlowState) -> dict[str, Any]:
        pipeline_id = state["pipeline_id"]
        failed_stage = state.get("failed_stage", "unknown")
        error = state.get("pipeline_error", "Pipeline failed")
        publish_event(
            {
                "event_type": "agent.failed",
                "stage": failed_stage,
                "pipeline_id": pipeline_id,
                "error": error,
            }
        )
        publish_event(
            {
                "event_type": "pipeline.failed",
                "pipeline_id": pipeline_id,
                "failed_stage": failed_stage,
                "error": error,
            }
        )
        return {"pipeline_status": "failed"}

    def route_after_stage(state: BikeFlowState) -> str:
        return "failure" if state.get("pipeline_status") == "failed" else "continue"

    graph = StateGraph(BikeFlowState)
    graph.add_node("pipeline_started", pipeline_started)
    graph.add_node("demand", demand_node)
    graph.add_node("anomaly", anomaly_node)
    graph.add_node("recommendation", recommendation_node)
    graph.add_node("complete", complete_node)
    graph.add_node("failure", failure_node)

    graph.add_edge(START, "pipeline_started")
    graph.add_edge("pipeline_started", "demand")
    graph.add_conditional_edges(
        "demand",
        route_after_stage,
        {"continue": "anomaly", "failure": "failure"},
    )
    graph.add_conditional_edges(
        "anomaly",
        route_after_stage,
        {"continue": "recommendation", "failure": "failure"},
    )
    graph.add_conditional_edges(
        "recommendation",
        route_after_stage,
        {"continue": "complete", "failure": "failure"},
    )
    graph.add_edge("complete", END)
    graph.add_edge("failure", END)

    return graph.compile()
