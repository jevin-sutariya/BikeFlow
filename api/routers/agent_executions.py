"""Asynchronous, role-protected agent execution API."""

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Literal, Optional

from confluent_kafka import Producer
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from psycopg2 import errors as pg_errors

from api.dependencies import require_role
from database.connection import DatabaseConnectionError, get_db_connection
from kafka.topics import ensure_topics

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/v1/agent-executions", tags=["agent executions"])

ExecutionType = Literal["demand", "anomaly", "recommendation", "workflow"]
REQUEST_TOPIC = os.getenv("KAFKA_REQUEST_TOPIC", "bikeflow.pipeline.requests")
EVENT_TOPIC = os.getenv("KAFKA_EVENT_TOPIC", "bikeflow.agent.events")


class ExecutionRequest(BaseModel):
    execution_type: ExecutionType


def _execution_row(row) -> dict:
    return {
        "execution_id": str(row[0]),
        "execution_type": row[1],
        "status": row[2],
        "requested_at": row[3],
        "started_at": row[4],
        "completed_at": row[5],
        "duration_seconds": row[6],
        "result_summary": row[7],
        "error_message": row[8],
        "retry_of": str(row[9]) if row[9] else None,
        "attempts": row[10],
    }


def _select_columns() -> str:
    return """
        execution_id, execution_type, status, queued_at, started_at,
        completed_at,
        EXTRACT(EPOCH FROM (
            COALESCE(completed_at, CURRENT_TIMESTAMP)
            - COALESCE(started_at, queued_at)
        )),
        result_summary, error_message, retry_of, attempts
    """


def _submit_execution(
    execution_type: ExecutionType,
    requested_by: int,
    retry_of: Optional[uuid.UUID] = None,
) -> dict:
    execution_id = uuid.uuid4()
    conn = None
    try:
        conn = get_db_connection(read_only=False)
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtext(%s))",
                (f"bikeflow-execution:{execution_type}",),
            )
            cursor.execute(
                """
                SELECT execution_id
                FROM agent_executions
                WHERE execution_type = %s AND status IN ('queued', 'running')
                LIMIT 1
                """,
                (execution_type,),
            )
            active = cursor.fetchone()
            if active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"A {execution_type} execution is already active "
                        f"({active[0]})"
                    ),
                )
            cursor.execute(
                """
                INSERT INTO agent_executions (
                    execution_id, execution_type, status, requested_by, retry_of
                )
                VALUES (%s, %s, 'queued', %s, %s)
                RETURNING execution_id, execution_type, status, queued_at,
                          started_at, completed_at, 0, result_summary,
                          error_message, retry_of, attempts
                """,
                (execution_id, execution_type, requested_by, retry_of),
            )
            response = _execution_row(cursor.fetchone())
        conn.commit()
    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except pg_errors.UniqueViolation as exc:
        if conn:
            conn.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A {execution_type} execution is already active",
        ) from exc
    except DatabaseConnectionError as exc:
        logger.error("Could not create agent execution: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Execution storage unavailable",
        ) from exc
    finally:
        if conn:
            conn.close()

    try:
        bootstrap_servers = os.getenv("KAFKA_BOOTSTRAP_SERVERS", "")
        if not bootstrap_servers:
            raise RuntimeError("KAFKA_BOOTSTRAP_SERVERS is not configured")
        ensure_topics(bootstrap_servers, [REQUEST_TOPIC, EVENT_TOPIC])
        producer = Producer(
            {
                "bootstrap.servers": bootstrap_servers,
                "client.id": "bikeflow-api",
                "acks": "all",
                "enable.idempotence": True,
                "message.timeout.ms": 10000,
            }
        )
        delivery_errors = []

        def on_delivery(error, _message):
            if error is not None:
                delivery_errors.append(str(error))

        payload = {
            "event_type": "agent_execution.requested",
            "execution_id": str(execution_id),
            "execution_type": execution_type,
            "requested_at": datetime.now(timezone.utc).isoformat(),
        }
        producer.produce(
            REQUEST_TOPIC,
            key=str(execution_id),
            value=json.dumps(payload),
            callback=on_delivery,
        )
        remaining = producer.flush(10)
        if remaining or delivery_errors:
            raise RuntimeError(
                f"Kafka delivery was not confirmed; remaining={remaining}, "
                f"errors={delivery_errors}"
            )
    except Exception as exc:
        logger.exception("Could not publish execution %s", execution_id)
        _mark_publish_failure(execution_id, str(exc))
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Execution was recorded but could not be queued with Kafka",
        ) from exc
    return response


def _mark_publish_failure(execution_id: uuid.UUID, message: str) -> None:
    conn = get_db_connection(read_only=False)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                """
                UPDATE agent_executions
                SET status = 'failed', error_message = %s,
                    completed_at = CURRENT_TIMESTAMP
                WHERE execution_id = %s AND status = 'queued'
                """,
                (message[:4000], execution_id),
            )
        conn.commit()
    finally:
        conn.close()


@router.post("/", status_code=status.HTTP_202_ACCEPTED)
def create_agent_execution(
    request: ExecutionRequest,
    user: dict = Depends(require_role("admin", "manager")),
):
    """Queue one agent stage or the complete LangGraph workflow."""
    return _submit_execution(request.execution_type, user["user_id"])


@router.get("/")
def list_agent_executions(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: dict = Depends(require_role("admin", "manager")),
):
    conn = get_db_connection(read_only=True)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_select_columns()}
                FROM agent_executions
                ORDER BY queued_at DESC
                LIMIT %s OFFSET %s
                """,
                (limit, offset),
            )
            return [_execution_row(row) for row in cursor.fetchall()]
    except DatabaseConnectionError as exc:
        logger.error("Execution history unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Execution history unavailable",
        ) from exc
    finally:
        conn.close()


@router.get("/{execution_id}")
def get_agent_execution(
    execution_id: uuid.UUID,
    user: dict = Depends(require_role("admin", "manager")),
):
    conn = get_db_connection(read_only=True)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                f"""
                SELECT {_select_columns()}
                FROM agent_executions
                WHERE execution_id = %s
                """,
                (execution_id,),
            )
            row = cursor.fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Execution not found")
            return _execution_row(row)
    finally:
        conn.close()


@router.post("/{execution_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_agent_execution(
    execution_id: uuid.UUID,
    user: dict = Depends(require_role("admin", "manager")),
):
    conn = get_db_connection(read_only=True)
    try:
        with conn.cursor() as cursor:
            cursor.execute(
                "SELECT execution_type, status FROM agent_executions WHERE execution_id = %s",
                (execution_id,),
            )
            row = cursor.fetchone()
    finally:
        conn.close()
    if not row:
        raise HTTPException(status_code=404, detail="Execution not found")
    if row[1] != "failed":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed executions can be retried",
        )
    return _submit_execution(row[0], user["user_id"], retry_of=execution_id)
