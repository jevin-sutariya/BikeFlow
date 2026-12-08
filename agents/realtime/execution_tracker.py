"""Route execution tracking for real-time monitoring.

Tracks:
- Which routes are active/completed
- Estimated completion times
- Bike movements (pickups/dropoffs)
- Route adherence (is truck following planned route)
- Operational metrics (distance traveled, time spent)

Used for real-time dashboards and dynamic re-routing decisions.
"""

from typing import Dict, List, Any, Optional
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from utils import get_logger

logger = get_logger(__name__)


class RouteStatus(Enum):
    """Status of a route during execution."""
    PENDING = "pending"  # Waiting to start
    ACTIVE = "active"  # Currently executing
    PAUSED = "paused"  # Temporarily stopped
    COMPLETED = "completed"  # Finished all stops
    FAILED = "failed"  # Encountered error
    CANCELLED = "cancelled"  # Cancelled before completion


class StopStatus(Enum):
    """Status of a single stop."""
    PENDING = "pending"  # Not yet visited
    IN_PROGRESS = "in_progress"  # Currently at stop
    COMPLETED = "completed"  # Finished at stop
    SKIPPED = "skipped"  # Skipped due to conditions
    FAILED = "failed"  # Failed to complete


@dataclass
class StopExecution:
    """Execution record for a single stop."""
    stop_sequence: int
    station_id: str
    stop_type: str  # "pickup" or "dropoff"
    planned_bikes: int
    actual_bikes: int = 0
    status: StopStatus = StopStatus.PENDING
    arrival_time: Optional[datetime] = None
    departure_time: Optional[datetime] = None
    duration_minutes: float = 0.0
    notes: str = ""

    def mark_in_progress(self) -> None:
        """Mark stop as in progress."""
        self.status = StopStatus.IN_PROGRESS
        self.arrival_time = datetime.utcnow()

    def mark_completed(self, actual_bikes: int) -> None:
        """Mark stop as completed."""
        self.status = StopStatus.COMPLETED
        self.actual_bikes = actual_bikes
        self.departure_time = datetime.utcnow()
        if self.arrival_time:
            duration = self.departure_time - self.arrival_time
            self.duration_minutes = duration.total_seconds() / 60

    def to_dict(self) -> Dict[str, Any]:
        """Export as dictionary."""
        return {
            "sequence": self.stop_sequence,
            "station_id": self.station_id,
            "type": self.stop_type,
            "status": self.status.value,
            "bikes_planned": self.planned_bikes,
            "bikes_actual": self.actual_bikes,
            "duration_minutes": round(self.duration_minutes, 1),
            "arrival": self.arrival_time.isoformat() if self.arrival_time else None,
            "departure": self.departure_time.isoformat() if self.departure_time else None,
        }


@dataclass
class RouteExecution:
    """Execution record for a complete route."""
    route_id: int
    truck_id: str
    status: RouteStatus = RouteStatus.PENDING
    planned_distance_km: float = 0.0
    actual_distance_km: float = 0.0
    planned_time_minutes: float = 0.0
    actual_time_minutes: float = 0.0
    planned_bikes_to_move: int = 0
    actual_bikes_moved: int = 0
    stops: List[StopExecution] = field(default_factory=list)
    start_time: Optional[datetime] = None
    end_time: Optional[datetime] = None
    current_stop_index: int = 0
    is_ahead_of_schedule: bool = False
    is_behind_schedule: bool = False

    def mark_started(self) -> None:
        """Mark route as started."""
        self.status = RouteStatus.ACTIVE
        self.start_time = datetime.utcnow()

    def mark_completed(self) -> None:
        """Mark route as completed."""
        self.status = RouteStatus.COMPLETED
        self.end_time = datetime.utcnow()
        if self.start_time:
            duration = self.end_time - self.start_time
            self.actual_time_minutes = duration.total_seconds() / 60

    def get_next_stop(self) -> Optional[StopExecution]:
        """Get next stop to execute."""
        for i in range(self.current_stop_index, len(self.stops)):
            if self.stops[i].status == StopStatus.PENDING:
                return self.stops[i]
        return None

    def complete_stop(self, stop_index: int, actual_bikes: int) -> None:
        """Mark a stop as completed."""
        if stop_index < len(self.stops):
            self.stops[stop_index].mark_completed(actual_bikes)
            self.actual_bikes_moved += actual_bikes
            self.current_stop_index = stop_index + 1

    def get_eta(self) -> Optional[datetime]:
        """Calculate estimated completion time.

        Uses: remaining stops × avg stop time + remaining distance / speed
        """
        if self.status != RouteStatus.ACTIVE or not self.start_time:
            return None

        # Calculate average metrics
        completed_stops = [s for s in self.stops if s.status == StopStatus.COMPLETED]
        remaining_stops = len(self.stops) - len(completed_stops)

        if not completed_stops:
            # No data yet, estimate
            avg_stop_time = self.planned_time_minutes / max(len(self.stops), 1)
        else:
            avg_stop_time = sum(s.duration_minutes for s in completed_stops) / len(
                completed_stops
            )

        # Estimate remaining time
        avg_speed_kmh = 20.0  # Typical truck speed
        remaining_distance = self.planned_distance_km - self.actual_distance_km
        remaining_distance_time = (remaining_distance / max(avg_speed_kmh, 1)) * 60

        estimated_remaining = (
            remaining_stops * avg_stop_time + remaining_distance_time
        )
        eta = datetime.utcnow() + timedelta(minutes=estimated_remaining)
        return eta

    def to_dict(self) -> Dict[str, Any]:
        """Export as dictionary."""
        eta = self.get_eta()
        return {
            "route_id": self.route_id,
            "truck_id": self.truck_id,
            "status": self.status.value,
            "progress": {
                "stops_completed": sum(
                    1 for s in self.stops if s.status == StopStatus.COMPLETED
                ),
                "stops_total": len(self.stops),
                "current_stop": self.current_stop_index + 1,
            },
            "metrics": {
                "planned_distance_km": round(self.planned_distance_km, 2),
                "actual_distance_km": round(self.actual_distance_km, 2),
                "planned_time_minutes": round(self.planned_time_minutes, 1),
                "actual_time_minutes": round(self.actual_time_minutes, 1),
                "bikes_planned": self.planned_bikes_to_move,
                "bikes_actual": self.actual_bikes_moved,
            },
            "timing": {
                "start_time": self.start_time.isoformat() if self.start_time else None,
                "end_time": self.end_time.isoformat() if self.end_time else None,
                "eta": eta.isoformat() if eta else None,
                "is_on_schedule": not (self.is_ahead_of_schedule or self.is_behind_schedule),
            },
            "stops": [s.to_dict() for s in self.stops],
        }


class ExecutionTracker:
    """Track execution of routes in real-time."""

    def __init__(self):
        """Initialize execution tracker."""
        self.routes: Dict[int, RouteExecution] = {}
        self.active_routes: List[int] = []
        self.completed_routes: List[int] = []
        self.last_update: Optional[datetime] = None

    def add_route(self, route_execution: RouteExecution) -> None:
        """Add a route to track."""
        self.routes[route_execution.route_id] = route_execution
        logger.info(f"Added route {route_execution.route_id} to tracker")

    def start_route(self, route_id: int) -> Optional[RouteExecution]:
        """Start execution of a route."""
        route = self.routes.get(route_id)
        if not route:
            logger.warning(f"Route {route_id} not found")
            return None

        route.mark_started()
        self.active_routes.append(route_id)
        logger.info(f"Started route {route_id}")
        return route

    def complete_stop(self, route_id: int, stop_index: int, actual_bikes: int) -> bool:
        """Complete a stop on a route.

        Args:
            route_id: ID of route
            stop_index: Index of stop in route
            actual_bikes: Bikes actually moved

        Returns:
            True if successful, False if route/stop not found
        """
        route = self.routes.get(route_id)
        if not route:
            logger.warning(f"Route {route_id} not found")
            return False

        route.complete_stop(stop_index, actual_bikes)
        logger.info(
            f"Completed stop {stop_index} on route {route_id}: {actual_bikes} bikes"
        )
        return True

    def complete_route(self, route_id: int, actual_distance_km: float) -> bool:
        """Complete execution of a route.

        Args:
            route_id: ID of route
            actual_distance_km: Total distance actually traveled

        Returns:
            True if successful, False if route not found
        """
        route = self.routes.get(route_id)
        if not route:
            logger.warning(f"Route {route_id} not found")
            return False

        route.actual_distance_km = actual_distance_km
        route.mark_completed()
        self.active_routes.remove(route_id)
        self.completed_routes.append(route_id)
        logger.info(
            f"Completed route {route_id}: {actual_distance_km:.1f}km, "
            f"{route.actual_bikes_moved} bikes"
        )
        return True

    def get_active_routes(self) -> List[RouteExecution]:
        """Get all active routes."""
        return [self.routes[rid] for rid in self.active_routes if rid in self.routes]

    def get_route_summary(self) -> Dict[str, Any]:
        """Get summary of all route executions."""
        active = self.get_active_routes()
        completed = [self.routes[rid] for rid in self.completed_routes]

        return {
            "active_routes": len(active),
            "completed_routes": len(completed),
            "total_bikes_moved": sum(r.actual_bikes_moved for r in completed),
            "total_distance_km": round(
                sum(r.actual_distance_km for r in completed), 2
            ),
            "average_efficiency": self._calculate_average_efficiency(completed),
            "active_routes_summary": [r.to_dict() for r in active],
        }

    @staticmethod
    def _calculate_average_efficiency(routes: List[RouteExecution]) -> float:
        """Calculate average efficiency (bikes per km).

        Args:
            routes: List of completed routes

        Returns:
            Average bikes delivered per km
        """
        if not routes:
            return 0.0

        total_bikes = sum(r.actual_bikes_moved for r in routes)
        total_distance = sum(r.actual_distance_km for r in routes)

        if total_distance == 0:
            return 0.0

        return round(total_bikes / total_distance, 2)
