"""Worker entry point for running the BikeFlow Anomaly Agent."""

import json
import sys
import traceback

from agents.anomaly.agent import AnomalyDetectionAgent
from database.connection import get_db_connection


def main() -> None:
    conn = get_db_connection()
    agent_run_id = None

    try:
        # Persist the run first so failures can also be recorded in agent_runs.
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agent_runs (agent_name, status)
                VALUES ('anomaly', 'running')
                RETURNING agent_run_id
                """
            )
            agent_run_id = cur.fetchone()[0]
        conn.commit()

        print(f"Anomaly Agent started. Run ID: {agent_run_id}", flush=True)

        agent = AnomalyDetectionAgent()
        result = agent.run(conn, agent_run_id)

        # Insert anomalies and mark the run completed in one transaction.
        # If the update fails, the anomaly inserts are rolled back as well.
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
                    result["input_window_start"],
                    result["input_window_end"],
                    result["eligible_metrics"],
                    json.dumps(result, default=str),
                    agent_run_id,
                ),
            )
        conn.commit()

        print("Anomaly Detection Agent completed successfully.", flush=True)
        print(json.dumps(result, indent=4, default=str), flush=True)

    except Exception as exc:
        conn.rollback()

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
                traceback.print_exc()

        print(f"Anomaly Agent failed: {exc}", file=sys.stderr, flush=True)
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
