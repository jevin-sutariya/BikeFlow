"""Public station catalog backed by the live GBFS feed and historical station data."""

from datetime import datetime
from threading import Lock
from time import monotonic
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel

from agents.realtime.api_client import CitiBikeAPIClient, StationStatus
from database.connection import DatabaseConnectionError, get_db_connection
from utils.geo import haversine_distance
from utils.station_mapping import resolve_historical_station_ids
from utils import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/stations", tags=["public stations"])

_gbfs_client = CitiBikeAPIClient()
_cache_lock = Lock()
_cached_stations: list[StationStatus] = []
_cache_updated_at = 0.0
_cache_ttl_seconds = 15
_historical_stations: Optional[list[dict]] = None
_historical_lock = Lock()


class StationCatalogItem(BaseModel):
    station_id: str
    station_name: Optional[str]
    latitude: float
    longitude: float
    capacity: Optional[int]
    available_bikes: Optional[int]
    available_docks: Optional[int]
    occupancy_percent: Optional[float]
    is_operational: Optional[bool]
    status: str
    last_updated: Optional[datetime]
    data_source: str
    historical_station_id: Optional[str] = None
    mapping_method: Optional[str] = None
    distance_km: Optional[float] = None


class StationCatalogPage(BaseModel):
    items: list[StationCatalogItem]
    total: int
    limit: int
    offset: int


def _get_gbfs_snapshot() -> list[StationStatus]:
    global _cached_stations, _cache_updated_at
    now = monotonic()
    if now - _cache_updated_at < _cache_ttl_seconds:
        return list(_cached_stations)
    with _cache_lock:
        now = monotonic()
        if now - _cache_updated_at < _cache_ttl_seconds:
            return list(_cached_stations)
        _cached_stations = _gbfs_client.get_all_stations()
        _cache_updated_at = monotonic()
        return list(_cached_stations)


def _get_historical_stations() -> list[dict]:
    global _historical_stations
    if _historical_stations is not None:
        return _historical_stations
    with _historical_lock:
        if _historical_stations is not None:
            return _historical_stations
        conn = get_db_connection(read_only=True)
        try:
            with conn.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT station_id, station_name, latitude, longitude
                    FROM stations
                    ORDER BY station_name NULLS LAST, station_id
                    """
                )
                _historical_stations = [
                    {
                        "station_id": row[0],
                        "station_name": row[1],
                        "latitude": row[2],
                        "longitude": row[3],
                    }
                    for row in cursor.fetchall()
                ]
        finally:
            conn.close()
        return _historical_stations


def _catalog_items() -> list[StationCatalogItem]:
    historical = _get_historical_stations()
    snapshot = _get_gbfs_snapshot()
    if not snapshot:
        return [
            StationCatalogItem(
                **station,
                capacity=None,
                available_bikes=None,
                available_docks=None,
                occupancy_percent=None,
                is_operational=None,
                status="No live data",
                last_updated=None,
                data_source="Historical database",
            )
            for station in historical
        ]

    gbfs_dicts = [
        {
            "station_id": station.station_id,
            "station_name": station.station_name,
            "latitude": station.latitude,
            "longitude": station.longitude,
        }
        for station in snapshot
    ]
    historical_ids = resolve_historical_station_ids(historical, gbfs_dicts)
    result = []
    for station in snapshot:
        operational = bool(
            station.is_installed and station.is_renting and station.is_returning
        )
        capacity = station.total_docks if station.total_docks > 0 else None
        available_bikes = (
            station.available_bikes if station.is_installed and capacity else None
        )
        available_docks = (
            station.available_docks if station.is_installed and capacity else None
        )
        occupancy = None
        if (
            capacity is not None
            and available_docks is not None
            and 0 <= available_docks <= capacity
        ):
            occupancy = round((capacity - available_docks) / capacity * 100, 1)

        historical_id = historical_ids.get(station.station_id)
        result.append(
            StationCatalogItem(
                station_id=station.station_id,
                station_name=station.station_name,
                latitude=station.latitude,
                longitude=station.longitude,
                capacity=capacity,
                available_bikes=available_bikes,
                available_docks=available_docks,
                occupancy_percent=occupancy,
                is_operational=operational,
                status="Operational" if operational else "Offline",
                last_updated=station.last_updated,
                data_source="Citi Bike GBFS",
                historical_station_id=historical_id,
                mapping_method=(
                    "exact normalized name and coordinates within 25 m"
                    if historical_id
                    else None
                ),
            )
        )
    return result


def get_live_station_counts() -> dict:
    items = _catalog_items()
    live = sum(item.last_updated is not None for item in items)
    timestamps = [item.last_updated for item in items if item.last_updated is not None]
    return {
        "total": len(items),
        "live": live,
        "without_live": len(items) - live,
        "last_updated": max(timestamps) if timestamps else None,
    }


def _filtered_items(
    search: Optional[str],
    status_filter: str,
) -> list[StationCatalogItem]:
    items = _catalog_items()
    if search:
        needle = search.casefold().strip()
        items = [
            item
            for item in items
            if needle in item.station_id.casefold()
            or needle in (item.station_name or "").casefold()
            or needle in (item.historical_station_id or "").casefold()
        ]
    if status_filter == "operational":
        items = [item for item in items if item.is_operational is True]
    elif status_filter == "offline":
        items = [item for item in items if item.is_operational is False]
    elif status_filter == "live":
        items = [item for item in items if item.last_updated is not None]
    elif status_filter == "no_live_data":
        items = [item for item in items if item.last_updated is None]
    return items


@router.get("/map", response_model=StationCatalogPage)
def list_public_stations(
    limit: int = Query(250, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    search: Optional[str] = Query(None, max_length=100),
    status_filter: str = Query("all", pattern="^(all|operational|offline|live|no_live_data)$"),
):
    """Return one batch of current GBFS stations with honest missing-data fields."""
    try:
        items = _filtered_items(search, status_filter)
        return StationCatalogPage(
            items=items[offset : offset + limit],
            total=len(items),
            limit=limit,
            offset=offset,
        )
    except DatabaseConnectionError as exc:
        logger.error("Historical station catalog unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Station catalog unavailable",
        )


@router.get("/nearby", response_model=list[StationCatalogItem])
def find_nearby_stations(
    latitude: float = Query(..., ge=-90, le=90),
    longitude: float = Query(..., ge=-180, le=180),
    radius_km: float = Query(2.0, ge=0.1, le=50),
    limit: int = Query(20, ge=1, le=100),
    bikes_available: bool = Query(False),
    docks_available: bool = Query(False),
):
    """Find nearby stations without discarding stations that lack live values."""
    try:
        candidates = []
        for item in _catalog_items():
            distance = haversine_distance(
                latitude, longitude, item.latitude, item.longitude
            )
            if distance > radius_km:
                continue
            if bikes_available and not (item.available_bikes and item.available_bikes > 0):
                continue
            if docks_available and not (item.available_docks and item.available_docks > 0):
                continue
            candidates.append((distance, item))
        candidates.sort(key=lambda result: result[0])
        return [
            item.model_copy(update={"distance_km": round(distance, 2)})
            for distance, item in candidates[:limit]
        ]
    except DatabaseConnectionError as exc:
        logger.error("Historical station catalog unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Station catalog unavailable",
        )


@router.get("/{station_id}", response_model=StationCatalogItem)
def get_public_station(station_id: str):
    """Resolve a current GBFS ID or a historical station ID without authentication."""
    try:
        for item in _catalog_items():
            if station_id in (item.station_id, item.historical_station_id):
                return item
        raise HTTPException(status_code=404, detail=f"Station {station_id} not found")
    except DatabaseConnectionError as exc:
        logger.error("Historical station catalog unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Station catalog unavailable",
        )
