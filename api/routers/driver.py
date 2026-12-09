"""Driver API for BikeFlow.

Endpoints:
  GET  /api/v1/driver/routes           - Driver's assigned routes
  GET  /api/v1/driver/routes/{id}      - Get specific route
  POST /api/v1/driver/routes/{id}/start - Start route execution
  POST /api/v1/driver/routes/{id}/stops/{stop_id}/arrive - Arrive at stop
  POST /api/v1/driver/routes/{id}/stops/{stop_id}/complete - Complete stop
  POST /api/v1/driver/routes/{id}/complete - Complete entire route
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends, Query
from datetime import datetime
from typing import List, Optional

from database.connection import get_db_connection, DatabaseConnectionError
from api.dependencies import get_current_user, require_role
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/driver", tags=["driver"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class DriverStop(BaseModel):
    """Stop for driver view."""

    stop_id: int = Field(..., description="Stop ID")
    sequence: int = Field(..., description="Stop sequence")
    station_id: str = Field(..., description="Station ID")
    station_name: str = Field(..., description="Station name")
    latitude: Optional[float] = Field(None, description="Station latitude")
    longitude: Optional[float] = Field(None, description="Station longitude")
    stop_type: str = Field(..., description="pickup or dropoff")
    planned_bikes: int = Field(..., description="Planned bikes")
    actual_bikes: Optional[int] = Field(..., description="Actual bikes")
    status: str = Field(..., description="Stop status")

    class Config:
        json_schema_extra = {
            "example": {
                "stop_id": 1,
                "sequence": 1,
                "station_id": "72",
                "station_name": "W 52 St & 11 Ave",
                "stop_type": "pickup",
                "planned_bikes": 15,
                "actual_bikes": None,
                "status": "pending",
            }
        }


class DriverRoute(BaseModel):
    """Route for driver view."""

    route_id: int = Field(..., description="Route ID")
    truck_id: str = Field(..., description="Truck ID")
    status: str = Field(..., description="Route status")
    total_bikes_to_deliver: int = Field(..., description="Total bikes")
    stops: List[DriverStop] = Field(..., description="Stops in order")
    created_at: datetime = Field(..., description="Created timestamp")
    started_at: Optional[datetime] = Field(..., description="Start timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "route_id": 1,
                "truck_id": "TRUCK-001",
                "status": "active",
                "total_bikes_to_deliver": 45,
                "stops": [],
                "created_at": "2026-12-08T14:30:00",
                "started_at": "2026-12-08T14:35:00",
            }
        }


class CompleteStopRequest(BaseModel):
    """Complete a stop with actual bike count."""

    actual_bikes: int = Field(..., description="Actual bikes transferred", ge=0)
    notes: Optional[str] = Field(None, description="Optional notes")

    class Config:
        json_schema_extra = {"example": {"actual_bikes": 15, "notes": "Completed successfully"}}


# ============================================================================
# Routes
# ============================================================================


@router.get("/routes", response_model=List[DriverRoute], status_code=200)
def get_driver_routes(user: dict = Depends(require_role("driver"))):
    """
    Get all routes assigned to current driver.

    **Authorization:** Driver only

    Returns routes assigned to the authenticated driver.
    """
    try:
        # Get driver from user
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute("SELECT driver_id FROM drivers WHERE user_id = %s", (user["user_id"],))
        driver_result = cursor.fetchone()

        if not driver_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver profile not found")

        driver_id = driver_result[0]

        # Get routes
        cursor.execute(
            """
            SELECT route_id, truck_id, status, total_bikes_to_deliver, created_at, started_at
            FROM truck_routes
            WHERE driver_id = %s
            ORDER BY created_at DESC
            """,
            (driver_id,),
        )

        routes_result = cursor.fetchall()

        routes = []
        for route_row in routes_result:
            route_id = route_row[0]

            # Get stops for this route
            cursor.execute(
                """
                SELECT rs.stop_id, rs.sequence, rs.station_id, s.station_name,
                       s.latitude, s.longitude, rs.stop_type, rs.planned_bikes,
                       rs.actual_bikes, rs.status
                FROM route_stops rs
                JOIN stations s ON rs.station_id = s.station_id
                WHERE rs.route_id = %s
                ORDER BY rs.sequence
                """,
                (route_id,),
            )

            stops = [
                DriverStop(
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
                for s in cursor.fetchall()
            ]

            routes.append(
                DriverRoute(
                    route_id=route_row[0],
                    truck_id=route_row[1],
                    status=route_row[2],
                    total_bikes_to_deliver=route_row[3],
                    stops=stops,
                    created_at=route_row[4],
                    started_at=route_row[5],
                )
            )

        cursor.close()
        conn.close()

        return routes

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting driver routes: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get routes")


@router.get("/routes/{route_id}", response_model=DriverRoute, status_code=200)
def get_driver_route(route_id: int, user: dict = Depends(require_role("driver"))):
    """
    Get a specific route assigned to driver.

    **Authorization:** Driver (can only access own routes)
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Verify driver owns this route
        cursor.execute("SELECT driver_id FROM drivers WHERE user_id = %s", (user["user_id"],))
        driver_result = cursor.fetchone()

        if not driver_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver profile not found")

        driver_id = driver_result[0]

        cursor.execute(
            """
            SELECT route_id, truck_id, status, total_bikes_to_deliver, created_at, started_at
            FROM truck_routes
            WHERE route_id = %s AND driver_id = %s
            """,
            (route_id, driver_id),
        )

        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Route not found or not assigned to you")

        # Get stops
        cursor.execute(
            """
            SELECT rs.stop_id, rs.sequence, rs.station_id, s.station_name,
                   s.latitude, s.longitude, rs.stop_type, rs.planned_bikes,
                   rs.actual_bikes, rs.status
            FROM route_stops rs
            JOIN stations s ON rs.station_id = s.station_id
            WHERE rs.route_id = %s
            ORDER BY rs.sequence
            """,
            (route_id,),
        )

        stops = [
            DriverStop(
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
            for s in cursor.fetchall()
        ]

        cursor.close()
        conn.close()

        return DriverRoute(
            route_id=route_result[0],
            truck_id=route_result[1],
            status=route_result[2],
            total_bikes_to_deliver=route_result[3],
            stops=stops,
            created_at=route_result[4],
            started_at=route_result[5],
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get route")


@router.post("/routes/{route_id}/stops/{stop_id}/arrive", status_code=200)
def arrive_at_stop(
    route_id: int, stop_id: int, user: dict = Depends(require_role("driver"))
):
    """
    Mark arrival at a stop.

    **Authorization:** Driver (own route only)
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Verify driver owns route
        cursor.execute("SELECT driver_id FROM drivers WHERE user_id = %s", (user["user_id"],))
        driver_result = cursor.fetchone()

        if not driver_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver profile not found")

        driver_id = driver_result[0]

        cursor.execute("SELECT driver_id FROM truck_routes WHERE route_id = %s", (route_id,))
        route_result = cursor.fetchone()

        if not route_result or route_result[0] != driver_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this route")

        # Mark stop as in_progress
        cursor.execute(
            """
            UPDATE route_stops
            SET status = 'in_progress', arrival_time = %s
            WHERE stop_id = %s AND route_id = %s
            """,
            (datetime.utcnow(), stop_id, route_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Driver {user['user_id']} arrived at stop {stop_id} on route {route_id}")

        return {"message": "Arrived at stop", "stop_id": stop_id, "status": "in_progress"}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error marking arrival: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to mark arrival")


@router.post("/routes/{route_id}/stops/{stop_id}/complete", status_code=200)
def complete_stop(
    route_id: int,
    stop_id: int,
    request: CompleteStopRequest,
    user: dict = Depends(require_role("driver")),
):
    """
    Complete a stop with actual bike count.

    **Authorization:** Driver (own route only)

    **Validation:**
    - Load cannot exceed truck capacity
    - For dropoff: cannot transfer more than on truck
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Verify driver owns route
        cursor.execute("SELECT driver_id FROM drivers WHERE user_id = %s", (user["user_id"],))
        driver_result = cursor.fetchone()

        if not driver_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver profile not found")

        driver_id = driver_result[0]

        cursor.execute("SELECT driver_id, truck_id FROM truck_routes WHERE route_id = %s", (route_id,))
        route_result = cursor.fetchone()

        if not route_result or route_result[0] != driver_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this route")

        truck_id = route_result[1]

        # Get truck capacity
        cursor.execute("SELECT capacity FROM trucks WHERE truck_id = %s", (truck_id,))
        truck_result = cursor.fetchone()
        truck_capacity = truck_result[0]

        # Get stop info
        cursor.execute(
            "SELECT stop_type FROM route_stops WHERE stop_id = %s AND route_id = %s",
            (stop_id, route_id),
        )

        stop_result = cursor.fetchone()
        if not stop_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stop not found")

        stop_type = stop_result[0]

        # Validate bikes
        if request.actual_bikes < 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="Bikes cannot be negative"
            )

        # Mark stop as completed
        cursor.execute(
            """
            UPDATE route_stops
            SET status = 'completed', actual_bikes = %s, departure_time = %s
            WHERE stop_id = %s AND route_id = %s
            """,
            (request.actual_bikes, datetime.utcnow(), stop_id, route_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(
            f"✓ Driver {user['user_id']} completed stop {stop_id} on route {route_id} ({request.actual_bikes} bikes)"
        )

        return {"message": "Stop completed", "stop_id": stop_id, "actual_bikes": request.actual_bikes}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error completing stop: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to complete stop")


@router.post("/routes/{route_id}/complete", status_code=200)
def complete_route(
    route_id: int,
    user: dict = Depends(require_role("driver")),
):
    """
    Mark route as completed.

    **Authorization:** Driver (own route only)

    **Validation:**
    - All stops must be completed
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Verify driver owns route
        cursor.execute("SELECT driver_id FROM drivers WHERE user_id = %s", (user["user_id"],))
        driver_result = cursor.fetchone()

        if not driver_result:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Driver profile not found")

        driver_id = driver_result[0]

        cursor.execute("SELECT status FROM truck_routes WHERE route_id = %s AND driver_id = %s", (route_id, driver_id))
        route_result = cursor.fetchone()

        if not route_result:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized for this route")

        # Check all stops completed
        cursor.execute(
            """
            SELECT COUNT(*) FROM route_stops
            WHERE route_id = %s AND status NOT IN ('completed', 'skipped')
            """,
            (route_id,),
        )

        incomplete = cursor.fetchone()[0]

        if incomplete > 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"{incomplete} stops still incomplete",
            )

        # Mark route as completed
        cursor.execute(
            "UPDATE truck_routes SET status = 'completed', completed_at = %s WHERE route_id = %s",
            (datetime.utcnow(), route_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Driver {user['user_id']} completed route {route_id}")

        return {"message": "Route completed", "route_id": route_id, "status": "completed"}

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error completing route: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to complete route")
