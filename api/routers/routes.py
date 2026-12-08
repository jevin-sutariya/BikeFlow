"""Routes API for BikeFlow.

Endpoints:
  GET  /api/v1/routes          - List routes
  POST /api/v1/routes          - Create route from recommendations
  GET  /api/v1/routes/{id}     - Get route details
  POST /api/v1/routes/{id}/assign  - Assign driver and truck
  POST /api/v1/routes/{id}/start   - Start route
  POST /api/v1/routes/{id}/cancel  - Cancel route
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends, Query
from datetime import datetime
from typing import List, Optional, Dict, Any

from database.connection import get_db_connection, DatabaseConnectionError
from api.dependencies import get_current_user, require_role
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/routes", tags=["routes"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class RouteStop(BaseModel):
    """Stop on a route."""

    stop_id: int = Field(..., description="Stop ID")
    sequence: int = Field(..., description="Stop sequence number")
    station_id: str = Field(..., description="Station ID")
    stop_type: str = Field(..., description="pickup or dropoff")
    planned_bikes: int = Field(..., description="Bikes to transfer")
    actual_bikes: Optional[int] = Field(..., description="Actual bikes transferred")
    status: str = Field(..., description="Stop status")

    class Config:
        json_schema_extra = {
            "example": {
                "stop_id": 1,
                "sequence": 1,
                "station_id": "72",
                "stop_type": "pickup",
                "planned_bikes": 15,
                "actual_bikes": None,
                "status": "pending",
            }
        }


class RouteList(BaseModel):
    """Route in list view."""

    route_id: int = Field(..., description="Route ID")
    truck_id: str = Field(..., description="Truck ID")
    driver_id: Optional[int] = Field(..., description="Assigned driver ID")
    status: str = Field(..., description="Route status")
    total_distance_km: Optional[float] = Field(..., description="Total distance")
    estimated_time_minutes: Optional[int] = Field(..., description="Estimated time")
    total_bikes_to_deliver: int = Field(..., description="Total bikes to deliver")
    created_at: datetime = Field(..., description="Created timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "route_id": 1,
                "truck_id": "TRUCK-001",
                "driver_id": None,
                "status": "pending",
                "total_distance_km": 25.5,
                "estimated_time_minutes": 120,
                "total_bikes_to_deliver": 45,
                "created_at": "2026-12-08T14:30:00",
            }
        }


class RouteDetail(RouteList):
    """Detailed route information."""

    total_bikes_to_collect: int = Field(..., description="Total bikes to collect")
    stops: List[RouteStop] = Field(..., description="Route stops")
    started_at: Optional[datetime] = Field(..., description="Start timestamp")
    completed_at: Optional[datetime] = Field(..., description="Completion timestamp")


class CreateRouteRequest(BaseModel):
    """Create route from recommendations."""

    recommendation_ids: List[int] = Field(..., description="Recommendation IDs to include")
    truck_id: str = Field(..., description="Truck to assign")

    class Config:
        json_schema_extra = {
            "example": {
                "recommendation_ids": [1, 2, 3],
                "truck_id": "TRUCK-001",
            }
        }


class AssignRouteRequest(BaseModel):
    """Assign driver to route."""

    driver_id: int = Field(..., description="Driver ID")

    class Config:
        json_schema_extra = {"example": {"driver_id": 1}}


# ============================================================================
# Routes
# ============================================================================


@router.get("/", response_model=List[RouteList], status_code=200)
def list_routes(
    limit: int = Query(50, ge=1, le=1000, description="Max results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    status_filter: Optional[str] = Query(None, description="Filter by status"),
    truck_id: Optional[str] = Query(None, description="Filter by truck"),
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    List routes with filtering.

    **Authorization:** Admin, Manager
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        where_clauses = []
        params = []

        if status_filter:
            where_clauses.append("status = %s")
            params.append(status_filter)

        if truck_id:
            where_clauses.append("truck_id = %s")
            params.append(truck_id)

        where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

        cursor.execute(
            f"""
            SELECT route_id, truck_id, driver_id, status, total_distance_km,
                   estimated_time_minutes, total_bikes_to_deliver, created_at
            FROM truck_routes
            WHERE {where_sql}
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            params + [limit, offset],
        )

        routes = cursor.fetchall()
        cursor.close()
        conn.close()

        return [
            RouteList(
                route_id=r[0],
                truck_id=r[1],
                driver_id=r[2],
                status=r[3],
                total_distance_km=r[4],
                estimated_time_minutes=r[5],
                total_bikes_to_deliver=r[6],
                created_at=r[7],
            )
            for r in routes
        ]

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error listing routes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list routes")


@router.get("/{route_id}", response_model=RouteDetail, status_code=200)
def get_route(
    route_id: int,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Get detailed route information with all stops.

    **Authorization:** Admin, Manager
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Get route details
        cursor.execute(
            """
            SELECT route_id, truck_id, driver_id, status, total_distance_km,
                   estimated_time_minutes, total_bikes_to_deliver, total_bikes_to_collect,
                   created_at, started_at, completed_at
            FROM truck_routes
            WHERE route_id = %s
            """,
            (route_id,),
        )

        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {route_id} not found")

        # Get stops
        cursor.execute(
            """
            SELECT stop_id, sequence, station_id, stop_type, planned_bikes,
                   actual_bikes, status
            FROM route_stops
            WHERE route_id = %s
            ORDER BY sequence
            """,
            (route_id,),
        )

        stops_result = cursor.fetchall()
        cursor.close()
        conn.close()

        stops = [
            RouteStop(
                stop_id=s[0],
                sequence=s[1],
                station_id=s[2],
                stop_type=s[3],
                planned_bikes=s[4],
                actual_bikes=s[5],
                status=s[6],
            )
            for s in stops_result
        ]

        return RouteDetail(
            route_id=route_result[0],
            truck_id=route_result[1],
            driver_id=route_result[2],
            status=route_result[3],
            total_distance_km=route_result[4],
            estimated_time_minutes=route_result[5],
            total_bikes_to_deliver=route_result[6],
            total_bikes_to_collect=route_result[7],
            created_at=route_result[8],
            started_at=route_result[9],
            completed_at=route_result[10],
            stops=stops,
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get route")


@router.post("/", response_model=RouteList, status_code=201)
def create_route(
    request: CreateRouteRequest,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Create a new route from approved recommendations.

    **Authorization:** Admin, Manager

    **Notes:**
    - Only approved recommendations can be included
    - Route starts as 'pending' until assigned and started
    - Distance and time are estimates
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Validate truck exists
        cursor.execute("SELECT truck_id FROM trucks WHERE truck_id = %s", (request.truck_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Truck {request.truck_id} not found")

        # Get recommendations
        placeholders = ",".join(["%s"] * len(request.recommendation_ids))
        cursor.execute(
            f"""
            SELECT recommendation_id, source_station_id, target_station_id,
                   suggested_bike_count
            FROM recommendations
            WHERE recommendation_id IN ({placeholders}) AND status = 'accepted'
            """,
            request.recommendation_ids,
        )

        recommendations = cursor.fetchall()

        if len(recommendations) != len(request.recommendation_ids):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Some recommendations not found or not approved",
            )

        # Create route
        total_bikes = sum(r[3] for r in recommendations)

        cursor.execute(
            """
            INSERT INTO truck_routes (truck_id, status, total_bikes_to_deliver, total_distance_km)
            VALUES (%s, 'pending', %s, 0)
            RETURNING route_id
            """,
            (request.truck_id, total_bikes),
        )

        route_id = cursor.fetchone()[0]

        # Create stops from recommendations
        for idx, rec in enumerate(recommendations, 1):
            # Pickup stop
            cursor.execute(
                """
                INSERT INTO route_stops (route_id, sequence, station_id, stop_type, planned_bikes, status)
                VALUES (%s, %s, %s, 'pickup', %s, 'pending')
                """,
                (route_id, idx * 2 - 1, rec[1], rec[3]),
            )

            # Dropoff stop
            cursor.execute(
                """
                INSERT INTO route_stops (route_id, sequence, station_id, stop_type, planned_bikes, status)
                VALUES (%s, %s, %s, 'dropoff', %s, 'pending')
                """,
                (route_id, idx * 2, rec[2], rec[3]),
            )

            # Link recommendation to route
            cursor.execute(
                """
                UPDATE recommendations
                SET assigned_route_id = %s
                WHERE recommendation_id = %s
                """,
                (route_id, rec[0]),
            )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Route {route_id} created by user {user['user_id']} with {len(recommendations)} recommendations")

        return RouteList(
            route_id=route_id,
            truck_id=request.truck_id,
            driver_id=None,
            status="pending",
            total_distance_km=0.0,
            estimated_time_minutes=0,
            total_bikes_to_deliver=total_bikes,
            created_at=datetime.utcnow(),
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error creating route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create route")


@router.post("/{route_id}/assign", status_code=200)
def assign_route(
    route_id: int,
    request: AssignRouteRequest,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Assign a driver to a route.

    **Authorization:** Admin, Manager

    **Route must be:** pending
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get route
        cursor.execute("SELECT status FROM truck_routes WHERE route_id = %s", (route_id,))
        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {route_id} not found")

        if route_result[0] != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Can only assign pending routes. Current status: {route_result[0]}",
            )

        # Validate driver
        cursor.execute("SELECT driver_id FROM drivers WHERE driver_id = %s", (request.driver_id,))
        if not cursor.fetchone():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Driver {request.driver_id} not found")

        # Assign
        cursor.execute(
            "UPDATE truck_routes SET driver_id = %s WHERE route_id = %s", (request.driver_id, route_id)
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Route {route_id} assigned to driver {request.driver_id} by user {user['user_id']}")

        return {"message": "Route assigned", "route_id": route_id, "driver_id": request.driver_id}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error assigning route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to assign route")


@router.post("/{route_id}/start", status_code=200)
def start_route(
    route_id: int,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Start executing a route.

    **Authorization:** Admin, Manager

    **Route must be:** pending and assigned to a driver
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get route
        cursor.execute("SELECT status, driver_id FROM truck_routes WHERE route_id = %s", (route_id,))
        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {route_id} not found")

        status_val, driver_id = route_result

        if status_val != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Can only start pending routes. Current status: {status_val}",
            )

        if not driver_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Route must be assigned to a driver first"
            )

        # Start route
        cursor.execute(
            "UPDATE truck_routes SET status = 'active', started_at = %s WHERE route_id = %s",
            (datetime.utcnow(), route_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Route {route_id} started by user {user['user_id']}")

        return {"message": "Route started", "route_id": route_id, "status": "active"}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error starting route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to start route")


@router.post("/{route_id}/cancel", status_code=200)
def cancel_route(
    route_id: int,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Cancel a route.

    **Authorization:** Admin, Manager

    **Route must not be:** completed or already cancelled
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get route
        cursor.execute("SELECT status FROM truck_routes WHERE route_id = %s", (route_id,))
        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Route {route_id} not found")

        current_status = route_result[0]

        if current_status in ("completed", "cancelled"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot cancel {current_status} routes",
            )

        # Cancel
        cursor.execute("UPDATE truck_routes SET status = 'cancelled' WHERE route_id = %s", (route_id,))

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Route {route_id} cancelled by user {user['user_id']}")

        return {"message": "Route cancelled", "route_id": route_id, "status": "cancelled"}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error cancelling route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to cancel route")
