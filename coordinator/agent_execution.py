"""Run BikeFlow agents and persist their lifecycle in ``agent_runs``."""

from __future__ import annotations

import json
from dataclasses import asdict
from utils.logging_config import get_logger
from typing import Any, Callable, Mapping
from config import get_config
from database.connection import get_db_connection

logger = get_logger(__name__)
AgentOperation = Callable[[Any, Any], dict[str, Any]]


def execute_tracked_agent(
    agent_name: str,
    operation: AgentOperation,
    *,
    pipeline_id: str | None = None,
    upstream_run_ids: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Execute one agent and persist success or failure for its run."""
    if pipeline_id is not None and (
        not isinstance(pipeline_id, str) or not pipeline_id.strip()
    ):
        raise ValueError("pipeline_id must be a non-empty string")
    conn = get_db_connection()
    agent_run_id = None
    run_context = {
        "pipeline_id": pipeline_id,
        "upstream_run_ids": dict(upstream_run_ids or {}),
    }

    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_runs (agent_name, status)
                VALUES (%s, 'running')
                RETURNING agent_run_id
                """,
                (agent_name,),
            )
            agent_run_id = cur.fetchone()[0]
        conn.commit()

        logger.info(
            "%s agent started: run_id=%s pipeline_id=%s",
            agent_name.title(),
            agent_run_id,
            pipeline_id,
        )
        result = operation(conn, agent_run_id)
        result["agent_run_id"] = str(agent_run_id)
        if pipeline_id is not None:
            result["pipeline_id"] = pipeline_id
        if upstream_run_ids:
            result["upstream_run_ids"] = dict(upstream_run_ids)

        records_processed = result.get(
            "records_processed",
            result.get("eligible_metrics", result.get("recommendations_created", 0)),
        )

        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agent_runs
                SET
                    status = 'completed',
                    input_window_start = %s,
                    input_window_end = %s,
                    records_processed = %s,
                    result_summary = %s::JSONB,
                    completed_at = CURRENT_TIMESTAMP,
                    error_message = NULL
                WHERE agent_run_id = %s
                """,
                (
                    result.get("input_window_start"),
                    result.get("input_window_end"),
                    int(records_processed or 0),
                    json.dumps(result, default=str),
                    agent_run_id,
                ),
            )
        conn.commit()
        logger.info(
            "%s agent completed: run_id=%s pipeline_id=%s",
            agent_name.title(),
            agent_run_id,
            pipeline_id,
        )
        return result

    except Exception as exc:
        conn.rollback()
        if agent_run_id is not None:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE agent_runs
                        SET status = 'failed',
                            error_message = %s,
                            result_summary = %s::JSONB,
                            completed_at = CURRENT_TIMESTAMP
                        WHERE agent_run_id = %s
                        """,
                        (
                            str(exc)[:4000],
                            json.dumps(run_context),
                            agent_run_id,
                        ),
                    )
                conn.commit()
            except Exception as tracking_error:
                conn.rollback()
                logger.exception(
                    "Could not persist failure for %s agent run %s",
                    agent_name,
                    agent_run_id,
                )
                raise RuntimeError(
                    f"{agent_name} agent failed and its failure status "
                    "could not be persisted"
                ) from tracking_error
        raise
    finally:
        conn.close()


def execute_demand_agent(*, pipeline_id: str | None = None) -> dict[str, Any]:
    from agents.demand.agent import DemandAnalysisAgent

    return execute_tracked_agent(
        "demand",
        lambda conn, _run_id: DemandAnalysisAgent(asdict(get_config().demand)).run(conn),
        pipeline_id=pipeline_id,
    )


def execute_anomaly_agent(*, pipeline_id: str | None = None) -> dict[str, Any]:
    from agents.anomaly.agent import AnomalyDetectionAgent

    return execute_tracked_agent(
        "anomaly",
        lambda conn, run_id: AnomalyDetectionAgent({
            **asdict(get_config().anomaly),
            "baseline_method": get_config().demand.forecasting_algorithm,
        }).run(conn, run_id),
        pipeline_id=pipeline_id,
    )

def execute_recommendation_agent(
    *, pipeline_id: str | None = None, anomaly_run_id: str | None = None
) -> dict[str, Any]:
    return execute_tracked_agent(
        "recommendation",
        lambda conn, run_id: _run_recommendation(conn, run_id, anomaly_run_id),
        pipeline_id=pipeline_id,
        upstream_run_ids={"anomaly": str(anomaly_run_id)} if anomaly_run_id else None,
    )


def _run_recommendation(conn, run_id, anomaly_run_id):
    from agents.recommendation.agent import RecommendationAgent

    config = get_config()
    recommendation = config.recommendation
    if recommendation.recommendation_strategy != "priority_weighted":
        raise ValueError("Only the priority_weighted recommendation strategy is supported")
    if recommendation.enable_live_status or recommendation.enable_nearby_alternatives:
        raise ValueError("Live status and nearby alternatives are not supported by this agent")
    return RecommendationAgent(
        time_zone=recommendation.time_zone,
        baseline_method=config.demand.forecasting_algorithm,
        min_snapshot_stations=recommendation.min_snapshot_stations,
        min_flow_pressure=recommendation.min_flow_pressure,
        max_distance_km=recommendation.max_distance_km,
        min_bikes_to_move=recommendation.min_bikes_to_move,
        max_bikes_per_recommendation=recommendation.max_bikes_per_recommendation,
        max_recommendations=recommendation.max_recommendations,
    ).run(conn, run_id, anomaly_run_id=anomaly_run_id)
