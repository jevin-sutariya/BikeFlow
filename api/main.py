import logging
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional
from pydantic import BaseModel

from kafka_integration.monitor import (
    get_kafka_status,
    get_kafka_topics,
    get_consumer_groups,
    get_recent_events,
)
import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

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


@app.get("/recommendations", response_model=RecommendationList)
def list_recommendations(
    status: Optional[str] = None,
    priority: Optional[str] = None,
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

    # Always select recommendations from the latest completed run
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
            ON r.agent_run_id = ar.agent_run_id
        LEFT JOIN stations AS source
            ON r.source_station_id = source.station_id
        LEFT JOIN stations AS target
            ON r.target_station_id = target.station_id
        WHERE
            ar.agent_name = 'recommendation'
            AND ar.status = 'completed'
            AND ar.agent_run_id = (
                SELECT agent_run_id
                FROM agent_runs
                WHERE agent_name = 'recommendation'
                  AND status = 'completed'
                ORDER BY completed_at DESC
                LIMIT 1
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

# ============================================================
# KAFKA MONITORING ENDPOINTS
# ============================================================


@app.get("/kafka/status", tags=["Kafka Monitoring"])
def kafka_status() -> dict:
    # Retrieves Kafka broker availability
    return get_kafka_status()


@app.get("/kafka/topics", tags=["Kafka Monitoring"])
def kafka_topics() -> dict:
    try:
        # Retrieves topics and partition metadata
        return get_kafka_topics()

    except Exception as exc:
        logger.exception("Could not retrieve Kafka topics")

        raise HTTPException(
            status_code=503,
            detail="Kafka topic information is unavailable",
        ) from exc


@app.get("/kafka/consumer-groups", tags=["Kafka Monitoring"])
def kafka_consumer_groups() -> dict:
    try:
        # Retrieves consumer groups, assignments and lag
        return get_consumer_groups()

    except Exception as exc:
        logger.exception("Could not retrieve Kafka consumer groups")

        raise HTTPException(
            status_code=503,
            detail="Kafka consumer group information is unavailable",
        ) from exc


@app.get("/kafka/events", tags=["Kafka Monitoring"])
def kafka_events(
    limit: int = Query(default=20, ge=1, le=100),
) -> dict:
    try:
        # Retrieves recent workflow and agent events
        return get_recent_events(limit=limit)

    except Exception as exc:
        logger.exception("Could not retrieve Kafka events")

        raise HTTPException(
            status_code=503,
            detail="Kafka event information is unavailable",
        ) from exc

# ============================================================
# KAFKA STATION ACTIVITY ENDPOINTS
# ============================================================

from kafka_integration.station_producer import publish_station_activity


class StationActivityRequest(BaseModel):
    limit: int = 30
    station_id: Optional[str] = None
    start_at: Optional[datetime] = None
    end_at: Optional[datetime] = None


@app.post("/kafka/station-activity/publish", tags=["Kafka Station Activity"])
def publish_station_activity_events(
    request: StationActivityRequest,
) -> dict:

    # Validates the requested batch size
    if not 1 <= request.limit <= 1000:
        raise HTTPException(
            status_code=422,
            detail="Limit must be between 1 and 1000",
        )

    # Validates timezone-aware timestamps
    for timestamp in (request.start_at, request.end_at):
        if timestamp is not None and timestamp.utcoffset() is None:
            raise HTTPException(
                status_code=422,
                detail="Timestamps must include a timezone offset",
            )

    # Validates the requested time range
    if request.start_at and request.end_at:
        if request.start_at >= request.end_at:
            raise HTTPException(
                status_code=422,
                detail="start_at must be before end_at",
            )

    try:
        # Publishes actual historical station activity
        return publish_station_activity(
            limit=request.limit,
            station_id=request.station_id,
            start_at=request.start_at,
            end_at=request.end_at,
        )

    except Exception as exc:
        logger.exception("Could not publish station activity")

        raise HTTPException(
            status_code=503,
            detail="Station activity publishing failed; "
                   "some events may already have been published",
        ) from exc
