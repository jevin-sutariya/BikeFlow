"""Kafka-triggered LangGraph coordinator worker."""

from __future__ import annotations

import json
import logging
import os
import signal
import time
import uuid
from datetime import date

from confluent_kafka import Consumer, KafkaError
from database.connection import get_db_connection
from coordinator.graph import build_bikeflow_graph
from coordinator.outbox import (
    publish_pending_recommendations,
    publish_pending_workflow_requests,
)
from coordinator.agent_execution import (
    execute_anomaly_agent,
    execute_demand_agent,
    execute_recommendation_agent,
)
from kafka_integration.agent_publisher import KafkaEventPublisher
from kafka_integration.topics import create_topics

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("bikeflow.coordinator.worker")
MAX_WORKFLOW_ATTEMPTS = 2


def _request_target_date(request) -> date | None:
    value = request.get("target_date")
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError("target_date must be an ISO date string")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ValueError("target_date must be an ISO date string") from exc


def main() -> None:
    request_topic = os.getenv("KAFKA_REQUEST_TOPIC", "bikeflow.pipeline.requests")
    bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "kafka:9092")
    create_topics()
    consumer = Consumer({
        "bootstrap.servers": bootstrap_servers,
        "group.id": os.getenv("KAFKA_COORDINATOR_GROUP", "bikeflow-langgraph-coordinator"),
        "auto.offset.reset": "earliest",
        "enable.auto.commit": False,
        "allow.auto.create.topics": True,
        "max.poll.interval.ms": int(os.getenv("KAFKA_MAX_POLL_INTERVAL_MS", "3600000")),
    })
    publisher = KafkaEventPublisher()
    graph = build_bikeflow_graph(publisher)
    stopping = False

    def request_stop(_signum, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)
    consumer.subscribe([request_topic])
    logger.info("Listening for pipeline requests on %s", request_topic)
    last_outbox_poll = 0.0

    try:
        while not stopping:
            now = time.monotonic()
            if now - last_outbox_poll >= 5:
                try:
                    published_requests = publish_pending_workflow_requests(publisher)
                    if published_requests:
                        logger.info(
                            "Published %s workflow request(s)", published_requests
                        )
                except Exception:
                    logger.exception("Could not dispatch workflow request outbox")
                try:
                    published = publish_pending_recommendations(publisher)
                    if published:
                        logger.info("Published %s recommendation event(s)", published)
                except Exception:
                    logger.exception("Could not dispatch recommendation outbox")
                last_outbox_poll = now

            message = consumer.poll(1.0)
            if message is None:
                continue
            if message.error():
                if message.error().code() == KafkaError._PARTITION_EOF:
                    continue
                logger.error("Kafka consumer error: %s", message.error())
                continue

            request = {}
            try:
                payload = json.loads(message.value().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise ValueError("Kafka request must be a JSON object")
                request = payload
                event_type = request.get("event_type")
                if event_type == "agent_execution.requested":
                    _process_tracked_execution(request, graph, publisher)
                elif event_type == "pipeline.requested":
                    pipeline_id = request.get("pipeline_id") or str(uuid.uuid4())
                    logger.info("Starting legacy BikeFlow pipeline %s", pipeline_id)
                    result = graph.invoke(
                        {
                            "pipeline_id": pipeline_id,
                            "requested_at": request.get("requested_at", ""),
                            **(
                                {"target_date": _request_target_date(request)}
                                if request.get("target_date") is not None
                                else {}
                            ),
                        }
                    )
                    logger.info(
                        "Pipeline %s finished with status %s",
                        pipeline_id,
                        result.get("pipeline_status", "unknown"),
                    )
                else:
                    logger.warning("Ignoring unsupported request event: %s", request.get("event_type"))
                    consumer.commit(message=message, asynchronous=False)
                    continue

                consumer.commit(message=message, asynchronous=False)

            except Exception as exc:
                logger.exception("Pipeline request failed")
                if request.get("event_type") == "agent_execution.requested":
                    _mark_execution_failed(request.get("execution_id"), exc)
                    publisher.publish({
                        "event_type": "agent_execution.failed",
                        "execution_id": request.get("execution_id"),
                        "execution_type": request.get("execution_type"),
                        "error": str(exc)[:4000],
                    })
                else:
                    publisher.publish({
                        "event_type": "pipeline.failed",
                        "pipeline_id": request.get("pipeline_id"),
                        "error": str(exc)[:4000],
                    })
                # Commit the poison/failed request so the service does not
                # endlessly replay it. Inspect agent_runs and submit a new ID
                # after correcting the error.
                try:
                    consumer.commit(message=message, asynchronous=False)
                except Exception:
                    logger.exception("Could not commit failed request offset")

    finally:
        try:
            published_requests = publish_pending_workflow_requests(publisher)
            if published_requests:
                logger.info("Published %s workflow request(s)", published_requests)
        except Exception:
            logger.exception("Could not flush workflow request outbox at shutdown")
        try:
            published = publish_pending_recommendations(publisher)
            if published:
                logger.info("Published %s recommendation event(s)", published)
        except Exception:
            logger.exception("Could not flush recommendation outbox at shutdown")
        consumer.close()
        publisher.close()
        logger.info("Coordinator worker stopped")


def _process_tracked_execution(request, graph, publisher) -> None:
    execution_id = str(uuid.UUID(request["execution_id"]))
    execution_type = request["execution_type"]
    lock_conn = get_db_connection()
    try:
        with lock_conn.cursor() as cursor:
            cursor.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                (execution_id,),
            )
            if not cursor.fetchone()[0]:
                logger.info("Execution %s is already being processed", execution_id)
                return
            cursor.execute(
                """
                UPDATE agent_executions
                SET status = 'running', started_at = CURRENT_TIMESTAMP,
                    attempts = attempts + 1
                WHERE execution_id = %s AND status IN ('queued', 'running')
                RETURNING execution_type, target_date, attempts
                """,
                (execution_id,),
            )
            claimed = cursor.fetchone()
        lock_conn.commit()
        if not claimed:
            logger.info("Skipping duplicate or non-queued execution %s", execution_id)
            return

        if claimed[0] != execution_type:
            raise ValueError("Execution type does not match the queued database record")
        target_date = claimed[1] or _request_target_date(request)
        attempt = claimed[2]
        logger.info("Starting %s agent execution %s", execution_type, execution_id)
        if execution_type not in {"demand", "anomaly", "recommendation", "workflow"}:
            raise ValueError(f"Unsupported execution type: {execution_type}")

        while True:
            try:
                if execution_type == "demand":
                    result = execute_demand_agent(
                        pipeline_id=str(execution_id), target_date=target_date
                    )
                elif execution_type == "anomaly":
                    result = execute_anomaly_agent(
                        pipeline_id=str(execution_id), target_date=target_date
                    )
                elif execution_type == "recommendation":
                    result = execute_recommendation_agent(
                        pipeline_id=str(execution_id), target_date=target_date
                    )
                else:
                    result = graph.invoke(
                        {
                            "pipeline_id": str(execution_id),
                            "requested_at": request.get("requested_at", ""),
                            **({"target_date": target_date} if target_date else {}),
                        }
                    )
            except Exception as exc:
                logger.exception("Execution %s raised an error", execution_id)
                result = {
                    "pipeline_status": "failed",
                    "pipeline_error": str(exc)[:4000],
                }

            failed = (
                execution_type == "workflow"
                and result.get("pipeline_status") == "failed"
            ) or "pipeline_error" in result
            if not failed or execution_type != "workflow" or attempt >= MAX_WORKFLOW_ATTEMPTS:
                break

            conn = get_db_connection()
            try:
                with conn.cursor() as cursor:
                    cursor.execute(
                        """
                        UPDATE agent_executions
                        SET attempts = attempts + 1, started_at = CURRENT_TIMESTAMP,
                            error_message = %s
                        WHERE execution_id = %s AND status = 'running'
                        RETURNING attempts
                        """,
                        (
                            result.get("pipeline_error", "Workflow stage failed")[:4000],
                            execution_id,
                        ),
                    )
                    updated = cursor.fetchone()
                conn.commit()
            finally:
                conn.close()
            if not updated:
                raise RuntimeError(f"Could not record retry for execution {execution_id}")
            attempt = updated[0]
            publisher.publish({
                "event_type": "agent_execution.retrying",
                "execution_id": execution_id,
                "execution_type": execution_type,
                "attempt": attempt,
                "max_attempts": MAX_WORKFLOW_ATTEMPTS,
                "error": result.get("pipeline_error", "Workflow stage failed"),
            })
            logger.warning(
                "Retrying workflow %s (attempt %s/%s)",
                execution_id,
                attempt,
                MAX_WORKFLOW_ATTEMPTS,
            )

        result_json = json.dumps(result, default=str)
        failed = (
            execution_type == "workflow"
            and result.get("pipeline_status") == "failed"
        ) or "pipeline_error" in result
        conn = get_db_connection()
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE agent_executions
                    SET status = %s, result_summary = %s::JSONB,
                        completed_at = CURRENT_TIMESTAMP, error_message = %s
                    WHERE execution_id = %s AND status = 'running'
                    """,
                    (
                        "failed" if failed else "completed",
                        result_json,
                        result.get("pipeline_error") if failed else None,
                        execution_id,
                    ),
                )
            conn.commit()
        finally:
            conn.close()
        publisher.publish(
            {
                "event_type": "agent_execution.failed" if failed else "agent_execution.completed",
                "execution_id": str(execution_id),
                "execution_type": execution_type,
                "result_summary": result,
                **({"error": result.get("pipeline_error")} if failed else {}),
            }
        )
        logger.info("Agent execution %s %s", execution_id, "failed" if failed else "completed")
    finally:
        lock_conn.close()


def _mark_execution_failed(execution_id, error: Exception) -> None:
    if not execution_id:
        return
    try:
        parsed_id = str(uuid.UUID(str(execution_id)))
    except ValueError:
        logger.error("Cannot persist failure for invalid execution ID %s", execution_id)
        return
    conn = get_db_connection()
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE agent_executions
                SET status = 'failed', error_message = %s,
                    completed_at = CURRENT_TIMESTAMP
                WHERE execution_id = %s AND status IN ('queued', 'running')
                """,
                (str(error)[:4000], parsed_id),
            )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    main()