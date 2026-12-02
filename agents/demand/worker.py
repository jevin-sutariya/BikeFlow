
"""
BikeFlow Demand Analysis Worker.

Responsible for:
1. Starting an agent run.
2. Executing the demand analysis agent.
3. Saving the execution summary.
4. Recording failures in agent_runs.
"""

import json

from database.connection import get_db_connection
from agents.demand.agent import DemandAnalysisAgent


def run_demand_worker():
    conn = get_db_connection()
    agent_run_id = None

    try:
        # Create and commit the execution record first.
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_runs (
                    agent_name,
                    status
                )
                VALUES ('demand', 'running')
                RETURNING agent_run_id
                """
            )

            agent_run_id = cur.fetchone()[0]

        conn.commit()

        print(f"Demand Agent started. Run ID: {agent_run_id}")

        # Execute the demand analysis.
        agent = DemandAnalysisAgent(
            min_baseline_samples=3,
            time_zone="America/New_York",
        )

        summary = agent.run(conn)

        # Mark execution as completed.
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agent_runs

                SET
                    status = 'completed',
                    input_window_start = %s,
                    input_window_end = %s,
                    records_processed = %s,
                    result_summary = %s::jsonb,
                    completed_at = CURRENT_TIMESTAMP

                WHERE agent_run_id = %s
                """,
                (
                    summary["input_window_start"],
                    summary["input_window_end"],
                    summary["records_processed"],
                    json.dumps(summary, default=str),
                    agent_run_id,
                ),
            )

        conn.commit()

        print("Demand Analysis Agent completed successfully.")

        return {
            "agent_run_id": str(agent_run_id),
            **summary,
        }

    except Exception as exc:
        # Roll back the agent's incomplete data changes.
        conn.rollback()

        # Preserve the failed execution in agent_runs.
        if agent_run_id is not None:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        UPDATE agent_runs

                        SET
                            status = 'failed',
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


if __name__ == "__main__":
    result = run_demand_worker()

    print("\nDemand Agent Result:")
    print(json.dumps(result, indent=4, default=str))
