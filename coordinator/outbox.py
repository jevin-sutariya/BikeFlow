"""Publish committed recommendation events from PostgreSQL's transactional outbox."""

from __future__ import annotations

import logging

from database.connection import get_db_connection

logger = logging.getLogger(__name__)


def publish_pending_workflow_requests(publisher, *, limit: int = 100) -> int:
    """Deliver queued workflow requests from their transactional outbox."""
    conn = get_db_connection()
    published_count = 0
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT execution_id, payload
                FROM workflow_request_outbox
                WHERE status = 'pending'
                ORDER BY created_at, execution_id
                LIMIT %s
                FOR UPDATE SKIP LOCKED
                """,
                (limit,),
            )
            requests = cursor.fetchall()

            for execution_id, payload in requests:
                delivered = publisher.publish_request(payload)
                if delivered:
                    cursor.execute(
                        """
                        UPDATE workflow_request_outbox
                        SET status = 'published', attempts = attempts + 1,
                            last_error = NULL, published_at = CURRENT_TIMESTAMP
                        WHERE execution_id = %s
                        """,
                        (execution_id,),
                    )
                    cursor.execute(
                        """
                        UPDATE agent_executions
                        SET error_message = NULL
                        WHERE execution_id = %s AND status = 'queued'
                        """,
                        (execution_id,),
                    )
                    published_count += 1
                else:
                    logger.error(
                        "Workflow request %s remains pending in Kafka outbox",
                        execution_id,
                    )
                    cursor.execute(
                        """
                        UPDATE workflow_request_outbox
                        SET attempts = attempts + 1,
                            last_error = 'Kafka delivery failed'
                        WHERE execution_id = %s
                        """,
                        (execution_id,),
                    )
                    cursor.execute(
                        """
                        UPDATE agent_executions
                        SET error_message = 'Kafka delivery failed'
                        WHERE execution_id = %s AND status = 'queued'
                        """,
                        (execution_id,),
                    )

        conn.commit()
        return published_count
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def publish_pending_recommendations(publisher, *, limit: int = 100) -> int:
    """Publish pending recommendation events, preserving rows on delivery failure."""
    conn = get_db_connection()
    published_count = 0
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT outbox_id, recommendation_id, pipeline_id, agent_run_id,
                       payload
                FROM recommendation_outbox
                WHERE status = 'pending'
                ORDER BY created_at, outbox_id
                LIMIT %s
                FOR UPDATE SKIP LOCKED
                """,
                (limit,),
            )
            events = cursor.fetchall()

            for outbox_id, recommendation_id, pipeline_id, agent_run_id, payload in events:
                delivered = publisher.publish_recommendation(
                    payload,
                    pipeline_id,
                    str(agent_run_id),
                    event_id=str(outbox_id),
                )
                if delivered:
                    cursor.execute(
                        """
                        UPDATE recommendation_outbox
                        SET status = 'published', attempts = attempts + 1,
                            last_error = NULL, published_at = CURRENT_TIMESTAMP
                        WHERE outbox_id = %s
                        """,
                        (outbox_id,),
                    )
                    published_count += 1
                else:
                    logger.error(
                        "Recommendation %s remains pending in Kafka outbox",
                        recommendation_id,
                    )
                    cursor.execute(
                        """
                        UPDATE recommendation_outbox
                        SET attempts = attempts + 1,
                            last_error = 'Kafka delivery failed'
                        WHERE outbox_id = %s
                        """,
                        (outbox_id,),
                    )

        conn.commit()
        return published_count
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
