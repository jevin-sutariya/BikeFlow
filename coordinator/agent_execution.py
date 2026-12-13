"""Run BikeFlow agents and persist their lifecycle in ``agent_runs``."""

from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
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
            if pipeline_id is not None:
                cur.execute(
                    """
                    SELECT agent_run_id, status, result_summary
                    FROM agent_runs
                    WHERE pipeline_id = %s AND agent_name = %s
                    FOR UPDATE
                    """,
                    (pipeline_id, agent_name),
                )
                existing_run = cur.fetchone()
            else:
                existing_run = None

            if existing_run and existing_run[1] == "completed":
                if not isinstance(existing_run[2], dict):
                    raise ValueError(
                        f"Completed {agent_name} run has no result summary"
                    )
                conn.commit()
                return existing_run[2]

            if existing_run:
                agent_run_id = existing_run[0]
                cur.execute(
                    """
                    UPDATE agent_runs
                    SET status = 'running', started_at = CURRENT_TIMESTAMP,
                        completed_at = NULL, error_message = NULL
                    WHERE agent_run_id = %s
                    """,
                    (agent_run_id,),
                )
            else:
                cur.execute(
                    """
                    INSERT INTO agent_runs (agent_name, status, pipeline_id)
                    VALUES (%s, 'running', %s)
                    RETURNING agent_run_id
                    """,
                    (agent_name, pipeline_id),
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


def execute_demand_agent(
    *, pipeline_id: str | None = None, target_date: date | None = None
) -> dict[str, Any]:
    from agents.demand.agent import DemandAnalysisAgent

    return execute_tracked_agent(
        "demand",
        lambda conn, _run_id: DemandAnalysisAgent(asdict(get_config().demand)).run(
            conn, target_date=target_date
        ),
        pipeline_id=pipeline_id,
    )


def execute_anomaly_agent(
    *, pipeline_id: str | None = None, target_date: date | None = None
) -> dict[str, Any]:
    from agents.anomaly.agent import AnomalyDetectionAgent

    return execute_tracked_agent(
        "anomaly",
        lambda conn, run_id: AnomalyDetectionAgent({
            **asdict(get_config().anomaly),
            "baseline_method": get_config().demand.forecasting_algorithm,
        }).run(conn, run_id, target_date=target_date),
        pipeline_id=pipeline_id,
    )

def execute_recommendation_agent(
    *,
    pipeline_id: str | None = None,
    anomaly_run_id: str | None = None,
    target_date: date | None = None,
) -> dict[str, Any]:
    return execute_tracked_agent(
        "recommendation",
        lambda conn, run_id: _run_recommendation(
            conn, run_id, anomaly_run_id, target_date, pipeline_id
        ),
        pipeline_id=pipeline_id,
        upstream_run_ids={"anomaly": str(anomaly_run_id)} if anomaly_run_id else None,
    )


def _run_recommendation(conn, run_id, anomaly_run_id, target_date, pipeline_id):
    from agents.recommendation.agent import RecommendationAgent

    config = get_config()
    recommendation = config.recommendation
    if recommendation.enable_live_status or recommendation.enable_nearby_alternatives:
        raise ValueError("Live status and nearby alternatives are not supported by this agent")
    result = RecommendationAgent(
        time_zone=recommendation.time_zone,
        baseline_method=config.demand.forecasting_algorithm,
        min_snapshot_stations=recommendation.min_snapshot_stations,
        min_flow_pressure=recommendation.min_flow_pressure,
        max_distance_km=recommendation.max_distance_km,
        min_bikes_to_move=recommendation.min_bikes_to_move,
        max_bikes_per_recommendation=recommendation.max_bikes_per_recommendation,
        max_recommendations=recommendation.max_recommendations,
        strategy=recommendation.recommendation_strategy,
    ).run(
        conn,
        run_id,
        anomaly_run_id=anomaly_run_id,
        target_date=target_date,
    )
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT recommendation_id, source_station_id, target_station_id,
                   priority_score, priority, suggested_bike_count, explanation,
                   evidence, status, created_at
            FROM recommendations
            WHERE recommendation_id = ANY(%s)
            ORDER BY recommendation_id
            """,
            (result["recommendation_ids"],),
        )
        columns = [description[0] for description in cur.description]
        result["recommendations"] = [
            dict(zip(columns, row)) for row in cur.fetchall()
        ]
        for recommendation in result["recommendations"]:
            cur.execute(
                """
                INSERT INTO recommendation_run_items (
                    agent_run_id, recommendation_id
                )
                VALUES (%s, %s)
                ON CONFLICT DO NOTHING
                """,
                (run_id, recommendation["recommendation_id"]),
            )
            if pipeline_id is not None:
                cur.execute(
                    """
                    INSERT INTO recommendation_outbox (
                        recommendation_id, pipeline_id, agent_run_id, payload
                    )
                    VALUES (%s, %s, %s, %s::JSONB)
                    ON CONFLICT (recommendation_id, pipeline_id) DO NOTHING
                    """,
                    (
                        recommendation["recommendation_id"],
                        pipeline_id,
                        run_id,
                        json.dumps(recommendation, default=str),
                    ),
                )
    return result
