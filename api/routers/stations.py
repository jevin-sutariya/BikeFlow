"""Stations API routes for BikeFlow.

Endpoints:
  GET  /api/v1/stations              - List all stations
  GET  /api/v1/stations/{station_id} - Get station details
  GET  /api/v1/stations/nearby       - Find nearby stations
  GET  /api/v1/stations/{id}/status  - Get live station status
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends, Query
from datetime import datetime
from typing import List, Optional

from database.connection import get_db_connection, DatabaseConnectionError
from utils.geo import haversine_distance
from api.dependencies import get_current_user
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/stations", tags=["stations"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class StationBase(BaseModel):
    """Base station information."""

    station_id: str = Field(..., description="Station ID")
    station_name: str = Field(..., description="Station name")
    latitude: float = Field(..., description="Latitude coordinate")
    longitude: float = Field(..., description="Longitude coordinate")


class StationList(StationBase):
    """Station in list view."""

    pass

    class Config:
        json_schema_extra = {
            "example": {
                "station_id": "72",
                "station_name": "W 52 St & 11 Ave",
                "latitude": 40.7637,
                "longitude": -73.9903,
            }
        }


class StationDetail(StationBase):
    """Detailed station information."""

    created_at: datetime = Field(..., description="Created timestamp")
    updated_at: datetime = Field(..., description="Updated timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "station_id": "72",
                "station_name": "W 52 St & 11 Ave",
                "latitude": 40.7637,
                "longitude": -73.9903,
                "created_at": "2026-01-01T00:00:00",
                "updated_at": "2026-12-08T14:30:00",
            }
        }


class LiveStationStatus(BaseModel):
    """Live station status from GBFS."""

    station_id: str = Field(..., description="Station ID")
    available_bikes: int = Field(..., description="Available bikes")
    available_docks: int = Field(..., description="Available docks")
    total_docks: int = Field(..., description="Total dock capacity")
    occupancy_percent: float = Field(..., description="Occupancy percentage")
    is_operational: bool = Field(..., description="Is station operational")
    last_updated: datetime = Field(..., description="Last update from GBFS")

    class Config:
        json_schema_extra = {
            "example": {
                "station_id": "72",
                "available_bikes": 15,
                "available_docks": 25,
                "total_docks": 40,
                "occupancy_percent": 62.5,
                "is_operational": True,
                "last_updated": "2026-12-08T14:30:00",
            }
        }


class NearbyStation(BaseModel):
    """Station with distance in nearby search."""

    station_id: str = Field(..., description="Station ID")
    station_name: str = Field(..., description="Station name")
    distance_km: float = Field(..., description="Distance from search point")
    available_bikes: int = Field(..., description="Available bikes")
    available_docks: int = Field(..., description="Available docks")
    occupancy_percent: float = Field(..., description="Occupancy percentage")
    is_operational: bool = Field(..., description="Is operational")
    last_updated: datetime = Field(..., description="Last update from GBFS")

    class Config:
        json_schema_extra = {
            "example": {
                "station_id": "72",
                "station_name": "W 52 St & 11 Ave",
                "distance_km": 0.45,
                "available_bikes": 15,
                "available_docks": 25,
                "occupancy_percent": 62.5,
                "is_operational": True,
                "last_updated": "2026-12-08T14:30:00",
            }
        }


# ============================================================================
# Routes
# ============================================================================


@router.get("/", response_model=List[StationList], status_code=200)
def list_stations(
    limit: int = Query(100, ge=1, le=1000, description="Max results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    user: dict = Depends(get_current_user),
):
    """
    List all stations.

    **Authorization:** All authenticated users

    Returns paginated list of all stations in the system.
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT station_id, station_name, latitude, longitude
            FROM stations
            ORDER BY station_name
            LIMIT %s OFFSET %s
            """,
            (limit, offset),
        )

        stations = cursor.fetchall()
        cursor.close()
        conn.close()

        return [
            StationList(
                station_id=s[0],
                station_name=s[1],
                latitude=s[2],
                longitude=s[3],
            )
            for s in stations
        ]

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error listing stations: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list stations")


@router.get("/{station_id}", response_model=StationDetail, status_code=200)
def get_station(
    station_id: str,
    user: dict = Depends(get_current_user),
):
    """
    Get detailed information for a specific station.

    **Authorization:** All authenticated users

    **Path Parameters:**
    - `station_id`: Station ID (e.g., "72")
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT station_id, station_name, latitude, longitude, created_at, updated_at
            FROM stations
            WHERE station_id = %s
            """,
            (station_id,),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Station {station_id} not found")

        return StationDetail(
            station_id=result[0],
            station_name=result[1],
            latitude=result[2],
            longitude=result[3],
            created_at=result[4],
            updated_at=result[5],
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting station: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get station")


@router.get("/nearby", response_model=List[NearbyStation], status_code=200)
def get_nearby_stations(
    latitude: float = Query(..., description="User latitude", ge=-90, le=90),
    longitude: float = Query(..., description="User longitude", ge=-180, le=180),
    radius_km: float = Query(2.0, description="Search radius in km", ge=0.1, le=50),
    limit: int = Query(20, ge=1, le=100, description="Max results"),
    bikes_available: bool = Query(False, description="Only stations with available bikes"),
    docks_available: bool = Query(False, description="Only stations with available docks"),
):
    """
    Find nearby stations (PUBLIC - no auth required).

    Uses Haversine distance calculation to find stations within search radius.

    **Query Parameters:**
    - `latitude`: User latitude (-90 to 90)
    - `longitude`: User longitude (-180 to 180)
    - `radius_km`: Search radius in kilometers (0.1 to 50)
    - `limit`: Max results to return (1 to 100)
    - `bikes_available`: Only show stations with bikes
    - `docks_available`: Only show stations with docks

    **Example:**
    ```
    GET /api/v1/stations/nearby?latitude=40.7128&longitude=-74.0060&radius_km=1.0
    ```
    """
    try:
        # Get all stations
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT s.station_id, s.station_name, s.latitude, s.longitude,
                   r.available_bikes, r.available_docks, r.total_docks,
                   r.occupancy_percent, r.is_operational, r.recorded_at
            FROM stations s
            LEFT JOIN realtime_metrics r ON s.station_id = r.station_id
            WHERE r.recorded_at = (
                SELECT MAX(recorded_at) FROM realtime_metrics WHERE station_id = s.station_id
            )
            ORDER BY s.station_name
            LIMIT 500
            """
        )

        all_stations = cursor.fetchall()
        cursor.close()
        conn.close()

        # Calculate distances and filter
        nearby = []

        for station in all_stations:
            (
                station_id,
                station_name,
                lat,
                lon,
                available_bikes,
                available_docks,
                total_docks,
                occupancy_percent,
                is_operational,
                recorded_at,
            ) = station

            # Skip if no live data
            if recorded_at is None:
                continue

            # Calculate distance
            distance = haversine_distance(latitude, longitude, lat, lon)

            # Check if within radius
            if distance > radius_km:
                continue

            # Apply filters
            if bikes_available and (available_bikes is None or available_bikes == 0):
                continue
            if docks_available and (available_docks is None or available_docks == 0):
                continue

            nearby.append(
                NearbyStation(
                    station_id=station_id,
                    station_name=station_name,
                    distance_km=round(distance, 2),
                    available_bikes=available_bikes or 0,
                    available_docks=available_docks or 0,
                    occupancy_percent=occupancy_percent or 0.0,
                    is_operational=is_operational or False,
                    last_updated=recorded_at,
                )
            )

        # Sort by distance and limit
        nearby.sort(key=lambda x: x.distance_km)
        return nearby[:limit]

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting nearby stations: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get nearby stations"
        )


@router.get("/{station_id}/status", response_model=LiveStationStatus, status_code=200)
def get_station_status(
    station_id: str,
    user: dict = Depends(get_current_user),
):
    """
    Get live status of a station from GBFS.

    **Authorization:** All authenticated users

    Returns current bike/dock availability and operational status.
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Get latest status
        cursor.execute(
            """
            SELECT station_id, available_bikes, available_docks, total_docks,
                   occupancy_percent, is_operational, recorded_at
            FROM realtime_metrics
            WHERE station_id = %s
            ORDER BY recorded_at DESC
            LIMIT 1
            """,
            (station_id,),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"No status data for station {station_id}"
            )

        return LiveStationStatus(
            station_id=result[0],
            available_bikes=result[1],
            available_docks=result[2],
            total_docks=result[3],
            occupancy_percent=result[4],
            is_operational=result[5],
            last_updated=result[6],
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting station status: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get station status")
