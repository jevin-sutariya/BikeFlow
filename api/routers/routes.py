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
from api.route_planner import plan_recommendation_route
from psycopg2.extras import Json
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
    station_name: Optional[str] = Field(None, description="Station name")
    latitude: Optional[float] = Field(None, description="Station latitude")
    longitude: Optional[float] = Field(None, description="Station longitude")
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
    starting_station_id: Optional[str] = None
    starting_station_name: Optional[str] = None
    starting_latitude: Optional[float] = None
    starting_longitude: Optional[float] = None
    routing_method: Optional[str] = None


class CreateRouteRequest(BaseModel):
    """Create route from recommendations."""

    recommendation_ids: List[int] = Field(
        ..., min_length=1, max_length=100, description="Recommendation IDs to include"
    )
    truck_id: str = Field(..., description="Truck to assign")
    starting_station_id: str = Field(..., min_length=1, max_length=100)

    class Config:
        json_schema_extra = {
            "example": {
                "recommendation_ids": [1, 2, 3],
                "truck_id": "TRUCK-001",
                "starting_station_id": "72",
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


@router.get("/resources", status_code=200)
def get_route_resources(
    user: dict = Depends(require_role("admin", "manager")),
):
    """Return real active trucks and unassigned accepted recommendations."""
    conn = None
    try:
        conn = get_db_connection(read_only=True)
        with conn.cursor() as cursor:
            cursor.execute(
                """
                SELECT truck_id, truck_name, capacity
                FROM trucks
                WHERE is_active IS TRUE
                ORDER BY truck_id
                """
            )
            trucks = [
                {"truck_id": row[0], "truck_name": row[1], "capacity": row[2]}
                for row in cursor.fetchall()
            ]
            cursor.execute(
                """
                SELECT r.recommendation_id, r.source_station_id,
                       source.station_name, source.latitude, source.longitude,
                       r.target_station_id, target.station_name,
                       target.latitude, target.longitude,
                       r.suggested_bike_count, r.priority, r.priority_score,
                       r.explanation, r.created_at
                FROM recommendations r
                LEFT JOIN stations source ON source.station_id = r.source_station_id
                LEFT JOIN stations target ON target.station_id = r.target_station_id
                WHERE r.status = 'accepted' AND r.assigned_route_id IS NULL
                ORDER BY r.priority_score DESC NULLS LAST, r.created_at DESC
                """
            )
            recommendations = [
                {
                    "recommendation_id": row[0],
                    "source_station_id": row[1],
                    "source_station_name": row[2],
                    "source_latitude": row[3],
                    "source_longitude": row[4],
                    "target_station_id": row[5],
                    "target_station_name": row[6],
                    "target_latitude": row[7],
                    "target_longitude": row[8],
                    "suggested_bike_count": row[9],
                    "priority": row[10],
                    "priority_score": row[11],
                    "explanation": row[12],
                    "created_at": row[13],
                }
                for row in cursor.fetchall()
            ]
        return {
            "trucks": trucks,
            "recommendations": recommendations,
            "max_route_distance_km": 50.0,
            "distance_method": "Haversine straight-line distance",
        }
    except DatabaseConnectionError as exc:
        logger.error("Route resources unavailable: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Route resources unavailable",
        ) from exc
    finally:
        if conn:
            conn.close()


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
            SELECT rs.stop_id, rs.sequence, rs.station_id, s.station_name,
                   s.latitude, s.longitude, rs.stop_type, rs.planned_bikes,
                   rs.actual_bikes, rs.status
            FROM route_stops rs
            LEFT JOIN stations s ON s.station_id = rs.station_id
            WHERE rs.route_id = %s
            ORDER BY rs.sequence
            """,
            (route_id,),
        )

        stops_result = cursor.fetchall()
        cursor.execute(
            """
            SELECT details
            FROM route_execution_logs
            WHERE route_id = %s AND event_type = 'route_generated'
            ORDER BY event_timestamp DESC
            LIMIT 1
            """,
            (route_id,),
        )
        generation_result = cursor.fetchone()
        cursor.close()
        conn.close()
        generation_details = generation_result[0] if generation_result else {}

        stops = [
            RouteStop(
                stop_id=s[0],
                sequence=s[1],
                station_id=s[2],
                station_name=s[3],
                latitude=s[4],
                longitude=s[5],
                stop_type=s[6],
                planned_bikes=s[7],
                actual_bikes=s[8],
                status=s[9],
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
            starting_station_id=generation_details.get("starting_station_id"),
            starting_station_name=generation_details.get("starting_station_name"),
            starting_latitude=generation_details.get("starting_latitude"),
            starting_longitude=generation_details.get("starting_longitude"),
            routing_method=generation_details.get("routing_method"),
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
    """Plan a feasible nearest-next route from accepted recommendations."""
    conn = None
    cursor = None
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()
        cursor.execute(
            """
            SELECT truck_id, capacity
            FROM trucks
            WHERE truck_id = %s AND is_active IS TRUE
            """,
            (request.truck_id,),
        )
        truck = cursor.fetchone()
        if not truck:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Truck {request.truck_id} not found")
        truck_id, truck_capacity = truck
        cursor.execute(
            f"""
            SELECT station_id, station_name, latitude, longitude
            FROM stations
            WHERE station_id = %s
            """,
            (request.starting_station_id,),
        )
        start = cursor.fetchone()
        if not start:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Starting station {request.starting_station_id} not found",
            )
        if start[2] is None or start[3] is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Starting station does not have coordinates",
            )
        cursor.execute(
            """
            SELECT r.recommendation_id, r.source_station_id, source.station_name,
                   source.latitude, source.longitude, r.target_station_id,
                   target.station_name, target.latitude, target.longitude,
                   r.suggested_bike_count, r.priority, r.priority_score
            FROM recommendations r
            LEFT JOIN stations source ON source.station_id = r.source_station_id
            LEFT JOIN stations target ON target.station_id = r.target_station_id
            WHERE r.recommendation_id = ANY(%s)
              AND r.status = 'accepted'
              AND r.assigned_route_id IS NULL
            ORDER BY r.recommendation_id
            """,
            (request.recommendation_ids,),
        )
        recommendation_rows = cursor.fetchall()
        if len(recommendation_rows) != len(set(request.recommendation_ids)):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Every recommendation must be accepted, unassigned, and valid",
            )
        recommendations = [
            {
                "recommendation_id": row[0],
                "source_station_id": row[1],
                "source_station_name": row[2],
                "source_latitude": row[3],
                "source_longitude": row[4],
                "target_station_id": row[5],
                "target_station_name": row[6],
                "target_latitude": row[7],
                "target_longitude": row[8],
                "suggested_bike_count": row[9],
                "priority": row[10],
                "priority_score": row[11],
            }
            for row in recommendation_rows
        ]
        start_station = {
            "station_id": start[0],
            "station_name": start[1],
            "latitude": start[2],
            "longitude": start[3],
        }
        try:
            plan = plan_recommendation_route(
                recommendations,
                start_station,
                truck_capacity=truck_capacity,
            )
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc
        cursor.execute(
            """
            INSERT INTO truck_routes (
                truck_id, status, total_distance_km, estimated_time_minutes,
                total_bikes_to_deliver, total_bikes_to_collect
            )
            VALUES (%s, 'pending', %s, %s, %s, %s)
            RETURNING route_id, created_at
            """,
            (
                truck_id,
                plan["total_distance_km"],
                plan["estimated_time_minutes"],
                plan["total_bikes"],
                plan["total_bikes"],
            ),
        )
        route_id, created_at = cursor.fetchone()
        for sequence, stop in enumerate(plan["stops"], 1):
            cursor.execute(
                """
                INSERT INTO route_stops (
                    route_id, sequence, station_id, stop_type, planned_bikes, status
                )
                VALUES (%s, %s, %s, %s, %s, 'pending')
                """,
                (
                    route_id,
                    sequence,
                    stop["station_id"],
                    stop["stop_type"],
                    stop["planned_bikes"],
                ),
            )
        cursor.execute(
            """
            UPDATE recommendations
            SET assigned_route_id = %s
            WHERE recommendation_id = ANY(%s)
              AND status = 'accepted'
              AND assigned_route_id IS NULL
            """,
            (route_id, request.recommendation_ids),
        )
        if cursor.rowcount != len(set(request.recommendation_ids)):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="A recommendation was assigned while this route was being created",
            )
        cursor.execute(
            """
            INSERT INTO route_execution_logs (route_id, event_type, details)
            VALUES (%s, 'route_generated', %s)
            """,
            (
                route_id,
                Json(
                    {
                        "starting_station_id": start_station["station_id"],
                        "starting_station_name": start_station["station_name"],
                        "starting_latitude": start_station["latitude"],
                        "starting_longitude": start_station["longitude"],
                        "routing_method": plan["algorithm"],
                        "distance_scope": plan["distance_scope"],
                        "truck_capacity": truck_capacity,
                        "recommendation_ids": request.recommendation_ids,
                        "max_route_distance_km": 50.0,
                    }
                ),
            ),
        )
        conn.commit()
        logger.info(
            "Route %s generated by user %s from %s accepted recommendations",
            route_id,
            user["user_id"],
            len(recommendations),
        )
        return RouteList(
            route_id=route_id,
            truck_id=truck_id,
            driver_id=None,
            status="pending",
            total_distance_km=plan["total_distance_km"],
            estimated_time_minutes=plan["estimated_time_minutes"],
            total_bikes_to_deliver=plan["total_bikes"],
            created_at=created_at,
        )

    except HTTPException:
        if conn:
            conn.rollback()
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error creating route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to create route")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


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
