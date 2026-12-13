import logging
import os
import json
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional
from uuid import UUID, uuid4

import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from database.connection import get_db_connection

load_dotenv()

logger = logging.getLogger(__name__)
app = FastAPI(title="BikeFlow API", version="0.1.0")


# Response structure
class Station(BaseModel):
    station_id: str
    station_name: Optional[str]
    latitude: Optional[float]
    longitude: Optional[float]


class StationList(BaseModel):
    count: int
    items: List[Station]


class HourlyMetric(BaseModel):
    station_id: str
    station_name: Optional[str]
    bucket_start: datetime
    pickup_count: int
    return_count: int
    net_flow: int


class HourlyMetricList(BaseModel):
    count: int
    items: List[HourlyMetric]


class MetricsDateRange(BaseModel):
    start_date: Optional[date]
    end_date: Optional[date]


class Recommendation(BaseModel):
    recommendation_id: int
    source_station_id: str
    source_station_name: Optional[str]
    target_station_id: str
    target_station_name: Optional[str]
    priority_score: Optional[float]
    priority: str
    suggested_bike_count: Optional[int]
    explanation: Optional[str]
    evidence: Optional[dict]
    status: str
    created_at: Optional[datetime]


class RecommendationList(BaseModel):
    count: int
    items: List[Recommendation]


class WorkflowRequest(BaseModel):
    target_date: date


class WorkflowStatus(BaseModel):
    execution_id: str
    target_date: Optional[date]
    status: str
    attempts: int
    error_message: Optional[str]
    result_summary: Optional[dict]


def fetch_rows(query: str, params: tuple = ()) -> list:
    password = os.getenv("POSTGRES_PASSWORD")
    if password is None:
        raise HTTPException(
            status_code=500,
            detail="POSTGRES_PASSWORD is not configured",
        )

    try:
        connection = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
            port=int(os.getenv("POSTGRES_PORT", "5433")),
            dbname=os.getenv("POSTGRES_DB", "bikeflow"),
            user=os.getenv("POSTGRES_USER", "postgres"),
            password=password,
        )
        try:
            with connection.cursor() as cursor:
                cursor.execute(query, params)
                return cursor.fetchall()
        finally:
            connection.close()
    except psycopg2.Error as exc:
        logger.exception("Could not query PostgreSQL")
        raise HTTPException(
            status_code=503,
            detail="The database query could not be completed",
        ) from exc


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/stations", response_model=StationList)
def list_stations(limit: int = Query(default=20, ge=1, le=10000)) -> StationList:
    rows = fetch_rows(
        """
        SELECT station_id, station_name, latitude, longitude
        FROM stations
        ORDER BY station_id
        LIMIT %s
        """,
        (limit,),
    )
    stations = [
        Station(
            station_id=row[0],
            station_name=row[1],
            latitude=row[2],
            longitude=row[3],
        )
        for row in rows
    ]
    return StationList(count=len(stations), items=stations)


@app.get("/metrics/date-range", response_model=MetricsDateRange)
def get_metrics_date_range() -> MetricsDateRange:
    rows = fetch_rows("""
        SELECT
            MIN(bucket_start AT TIME ZONE 'UTC')::date,
            MAX(bucket_start AT TIME ZONE 'UTC')::date
        FROM station_hourly_metrics
        """)
    return MetricsDateRange(start_date=rows[0][0], end_date=rows[0][1])


@app.get("/metrics", response_model=HourlyMetricList)
def list_hourly_metrics(
    start_date: date,
    end_date: date,
    station_id: Optional[str] = None,
    limit: int = Query(default=10000, ge=1, le=10000),
) -> HourlyMetricList:
    if start_date > end_date:
        raise HTTPException(
            status_code=422,
            detail="start_date must be on or before end_date",
        )

    start_at = datetime.combine(start_date, time.min, tzinfo=timezone.utc)
    end_at = datetime.combine(
        end_date + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc,
    )
    conditions = ["m.bucket_start >= %s", "m.bucket_start < %s"]
    params = [start_at, end_at]

    if station_id:
        conditions.append("m.station_id = %s")
        params.append(station_id)
    params.append(limit)

    rows = fetch_rows(
        f"""
        SELECT
            m.station_id,
            s.station_name,
            m.bucket_start,
            m.pickup_count,
            m.return_count,
            m.net_flow
        FROM station_hourly_metrics AS m
        JOIN stations AS s ON s.station_id = m.station_id
        WHERE {" AND ".join(conditions)}
        ORDER BY m.bucket_start, m.station_id
        LIMIT %s
        """,
        tuple(params),
    )
    metrics = [
        HourlyMetric(
            station_id=row[0],
            station_name=row[1],
            bucket_start=row[2],
            pickup_count=row[3],
            return_count=row[4],
            net_flow=row[5],
        )
        for row in rows
    ]
    return HourlyMetricList(count=len(metrics), items=metrics)


def _workflow_status(row) -> WorkflowStatus:
    return WorkflowStatus(
        execution_id=row[0],
        target_date=row[1],
        status=row[2],
        attempts=row[3],
        error_message=row[4],
        result_summary=row[5],
    )


def _workflow_request_payload(execution_id: str, target_date: date) -> dict:
    return {
        "event_type": "agent_execution.requested",
        "execution_id": execution_id,
        "execution_type": "workflow",
        "target_date": target_date.isoformat(),
        "requested_at": datetime.now(timezone.utc).isoformat(),
    }


@app.post("/workflows", response_model=WorkflowStatus, status_code=202)
def submit_workflow(request: WorkflowRequest) -> WorkflowStatus:
    execution_id = str(uuid4())
    start_at = datetime.combine(request.target_date, time.min, tzinfo=timezone.utc)
    end_at = start_at + timedelta(days=1)
    connection = None
    try:
        connection = get_db_connection()
        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT EXISTS (
                    SELECT 1
                    FROM station_hourly_metrics
                    WHERE bucket_start >= %s AND bucket_start < %s
                )
                """,
                (start_at, end_at),
            )
            if not cursor.fetchone()[0]:
                raise HTTPException(
                    status_code=422,
                    detail="No station-hour data exists for the selected date",
                )
            cursor.execute(
                """
                INSERT INTO agent_executions (
                    execution_id, execution_type, target_date
                )
                VALUES (%s, 'workflow', %s)
                RETURNING execution_id::text, target_date, status, attempts,
                          error_message, result_summary
                """,
                (execution_id, request.target_date),
            )
            row = cursor.fetchone()
            cursor.execute(
                """
                INSERT INTO workflow_request_outbox (execution_id, payload)
                VALUES (%s, %s::JSONB)
                """,
                (
                    execution_id,
                    json.dumps(
                        _workflow_request_payload(
                            execution_id, request.target_date
                        )
                    ),
                ),
            )
        connection.commit()
    except HTTPException:
        connection.rollback()
        raise
    except psycopg2.Error as exc:
        if connection is not None:
            connection.rollback()
        logger.exception("Could not create workflow execution")
        raise HTTPException(
            status_code=503,
            detail="The workflow could not be recorded",
        ) from exc
    finally:
        if connection is not None:
            connection.close()

    return _workflow_status(row)


@app.get("/workflows/{execution_id}", response_model=WorkflowStatus)
def get_workflow_status(execution_id: str) -> WorkflowStatus:
    try:
        parsed_id = str(UUID(execution_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid execution ID") from exc
    rows = fetch_rows(
        """
        SELECT execution_id::text, target_date, status, attempts,
               error_message, result_summary
        FROM agent_executions
        WHERE execution_id = %s AND execution_type = 'workflow'
        """,
        (parsed_id,),
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workflow execution not found")
    return _workflow_status(rows[0])


@app.post(
    "/workflows/{execution_id}/retry",
    response_model=WorkflowStatus,
    status_code=202,
)
def retry_workflow(execution_id: str) -> WorkflowStatus:
    try:
        parsed_id = str(UUID(execution_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Invalid execution ID") from exc
    connection = None
    try:
        connection = get_db_connection()
        with connection.cursor() as cursor:
            cursor.execute(
                """
                UPDATE agent_executions
                SET status = 'queued', attempts = 0, result_summary = NULL,
                    error_message = NULL, started_at = NULL, completed_at = NULL
                WHERE execution_id = %s AND execution_type = 'workflow'
                  AND status = 'failed' AND target_date IS NOT NULL
                RETURNING execution_id::text, target_date, status, attempts,
                          error_message, result_summary
                """,
                (parsed_id,),
            )
            row = cursor.fetchone()
            if row and row[1] is not None:
                cursor.execute(
                    """
                    INSERT INTO workflow_request_outbox (execution_id, payload)
                    VALUES (%s, %s::JSONB)
                    ON CONFLICT (execution_id) DO UPDATE
                    SET payload = EXCLUDED.payload, status = 'pending',
                        attempts = 0, last_error = NULL, published_at = NULL
                    """,
                    (
                        parsed_id,
                        json.dumps(
                            _workflow_request_payload(parsed_id, row[1])
                        ),
                    ),
                )
        connection.commit()
    except psycopg2.Error as exc:
        if connection is not None:
            connection.rollback()
        logger.exception("Could not queue workflow retry %s", parsed_id)
        raise HTTPException(
            status_code=503,
            detail="The workflow retry could not be recorded",
        ) from exc
    finally:
        if connection is not None:
            connection.close()

    if not row:
        raise HTTPException(
            status_code=409,
            detail="Only a failed workflow can be retried",
        )
    return _workflow_status(row)


@app.get("/recommendations", response_model=RecommendationList)
def list_recommendations(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    execution_id: Optional[str] = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> RecommendationList:

    # Validate filters
    allowed_statuses = {"pending", "accepted", "rejected", "completed"}
    allowed_priorities = {"low", "medium", "high", "critical"}

    if status and status not in allowed_statuses:
        raise HTTPException(
            status_code=422,
            detail="Invalid recommendation status",
        )

    if priority and priority not in allowed_priorities:
        raise HTTPException(
            status_code=422,
            detail="Invalid recommendation priority",
        )
    if execution_id is not None:
        try:
            execution_id = str(UUID(execution_id))
        except ValueError as exc:
            raise HTTPException(
                status_code=422, detail="Invalid execution ID"
            ) from exc

    rows = fetch_rows(
        """
        SELECT
            r.recommendation_id,
            r.source_station_id,
            source.station_name,
            r.target_station_id,
            target.station_name,
            r.priority_score,
            r.priority,
            r.suggested_bike_count,
            r.explanation,
            r.evidence,
            r.status,
            r.created_at
        FROM recommendations AS r
        JOIN agent_runs AS ar
            ON ar.agent_name = 'recommendation'
           AND ar.status = 'completed'
        LEFT JOIN recommendation_run_items AS rri
            ON rri.agent_run_id = ar.agent_run_id
           AND rri.recommendation_id = r.recommendation_id
        LEFT JOIN stations AS source
            ON r.source_station_id = source.station_id
        LEFT JOIN stations AS target
            ON r.target_station_id = target.station_id
        WHERE
            (r.agent_run_id = ar.agent_run_id OR rri.agent_run_id = ar.agent_run_id)
            AND (
                (%s IS NOT NULL AND ar.pipeline_id = %s)
                OR (
                    %s IS NULL
                    AND ar.agent_run_id = (
                        SELECT agent_run_id
                        FROM agent_runs
                        WHERE agent_name = 'recommendation'
                          AND status = 'completed'
                        ORDER BY completed_at DESC
                        LIMIT 1
                    )
                )
            )
            AND (%s IS NULL OR r.status = %s)
            AND (%s IS NULL OR r.priority = %s)
        ORDER BY
            CASE r.priority
                WHEN 'critical' THEN 1
                WHEN 'high' THEN 2
                WHEN 'medium' THEN 3
                WHEN 'low' THEN 4
            END,
            r.priority_score DESC NULLS LAST
        LIMIT %s
        """,
        (
            execution_id,
            execution_id,
            execution_id,
            status,
            status,
            priority,
            priority,
            limit,
        ),
    )

    recommendations = [
        Recommendation(
            recommendation_id=row[0],
            source_station_id=row[1],
            source_station_name=row[2],
            target_station_id=row[3],
            target_station_name=row[4],
            priority_score=row[5],
            priority=row[6],
            suggested_bike_count=row[7],
            explanation=row[8],
            evidence=row[9],
            status=row[10],
            created_at=row[11],
        )
        for row in rows
    ]

    return RecommendationList(
        count=len(recommendations),
        items=recommendations,
    )
