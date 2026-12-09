"""Execute a BikeFlow agent and persist its lifecycle in agent_runs."""

from __future__ import annotations

import json
from typing import Any, Callable

from database.connection import get_db_connection


AgentOperation = Callable[[Any, Any], dict[str, Any]]


def execute_tracked_agent(
    agent_name: str,
    operation: AgentOperation,
) -> dict[str, Any]:
    """Run one agent with the same running/completed/failed tracking as workers."""
    conn = get_db_connection()
    agent_run_id = None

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

        print(f"{agent_name.title()} Agent started. Run ID: {agent_run_id}", flush=True)
        result = operation(conn, agent_run_id)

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
        result["agent_run_id"] = str(agent_run_id)
        print(f"{agent_name.title()} Agent completed successfully.", flush=True)
        print(json.dumps(result, indent=4, default=str), flush=True)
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
                            completed_at = CURRENT_TIMESTAMP
                        WHERE agent_run_id = %s
                        """,
                        (str(exc)[:4000], agent_run_id),
                    )
                conn.commit()
            except Exception:
                conn.rollback()
        raise
    finally:
        conn.close()


def execute_demand_agent() -> dict[str, Any]:
    from agents.demand.agent import DemandAnalysisAgent
    from config import get_config

    return execute_tracked_agent(
        "demand",
        lambda conn, _run_id: DemandAnalysisAgent(get_config().demand).run(conn),
    )


def execute_anomaly_agent() -> dict[str, Any]:
    from agents.anomaly.agent import AnomalyDetectionAgent
    from config import get_config

    return execute_tracked_agent(
        "anomaly",
        lambda conn, run_id: AnomalyDetectionAgent(get_config().anomaly).run(
            conn, run_id
        ),
    )


def execute_recommendation_agent() -> dict[str, Any]:
    from agents.recommendation.agent import RecommendationAgent

    return execute_tracked_agent(
        "recommendation",
        lambda conn, run_id: RecommendationAgent().run(conn, run_id),
    )
