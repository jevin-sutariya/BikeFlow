"""Run BikeFlow agents and persist their lifecycle in ``agent_runs``."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Mapping

from database.connection import get_db_connection

logger = logging.getLogger(__name__)

AgentOperation = Callable[[Any, Any], dict[str, Any]]


def execute_tracked_agent(
    agent_name: str,
    operation: AgentOperation,
    *,
    pipeline_id: str | None = None,
    upstream_run_ids: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Execute one agent and persist success or failure for its run."""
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
            agent_name,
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
            agent_name,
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
    *, pipeline_id: str | None = None
) -> dict[str, Any]:
    from agents.demand.agent import DemandAnalysisAgent

    return execute_tracked_agent(
        "demand",
        lambda conn, _run_id: DemandAnalysisAgent().run(conn),
        pipeline_id=pipeline_id,
    )


def execute_anomaly_agent(
    *, pipeline_id: str | None = None
) -> dict[str, Any]:
    from agents.anomaly.agent import AnomalyDetectionAgent

    return execute_tracked_agent(
        "anomaly",
        lambda conn, run_id: AnomalyDetectionAgent().run(conn, run_id),
        pipeline_id=pipeline_id,
    )


def execute_recommendation_agent(
    *,
    pipeline_id: str | None = None,
    anomaly_run_id: str | None = None,
) -> dict[str, Any]:
    from agents.recommendation.agent import RecommendationAgent

    upstream_run_ids = (
        {"anomaly": anomaly_run_id} if anomaly_run_id is not None else None
    )
    return execute_tracked_agent(
        "recommendation",
        lambda conn, run_id: RecommendationAgent().run(
            conn,
            run_id,
            anomaly_run_id=anomaly_run_id,
        ),
        pipeline_id=pipeline_id,
        upstream_run_ids=upstream_run_ids,
    )
