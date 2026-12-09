import logging
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import List, Optional

import psycopg2
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

load_dotenv()

logger = logging.getLogger(__name__)
app = FastAPI(title="BikeFlow API", version="0.1.0")

#Response structure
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
    rows = fetch_rows(
        """
        SELECT
            MIN(bucket_start AT TIME ZONE 'UTC')::date,
            MAX(bucket_start AT TIME ZONE 'UTC')::date
        FROM station_hourly_metrics
        """
    )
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