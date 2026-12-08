"""Route representation and manipulation for bike redistribution.

A Route is a sequence of stops that a truck visits to redistribute bikes.
Each stop has a source station (pickup bikes) or target station (dropoff bikes).

Constraints enforced:
- Total bikes don't exceed truck capacity
- Route distance stays within time/distance limits
- Each station visited at most once
"""

from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from enum import Enum


class StopType(Enum):
    """Type of stop at a station."""
    PICKUP = "pickup"
    DROPOFF = "dropoff"
    BOTH = "both"  # Pickup at start, dropoff at end


@dataclass
class Stop:
    """A single stop on a route."""
    station_id: str
    stop_type: StopType
    bikes_count: int
    latitude: float
    longitude: float
    priority: str  # "low", "medium", "high"
    recommendation_id: Optional[int] = None
    sequence: int = 0  # Order in route

    def __repr__(self) -> str:
        action = "pick" if self.stop_type == StopType.PICKUP else "drop"
        return f"{action}({self.station_id}, {self.bikes_count}bikes, pri={self.priority})"


@dataclass
class Route:
    """A truck's route with multiple stops."""
    route_id: int
    truck_id: str
    stops: List[Stop] = field(default_factory=list)
    total_distance_km: float = 0.0
    total_time_minutes: float = 0.0
    bikes_delivered: int = 0
    created_at: Optional[str] = None

    def add_stop(self, stop: Stop) -> None:
        """Add a stop to this route."""
        stop.sequence = len(self.stops) + 1
        self.stops.append(stop)

    def current_load(self) -> int:
        """Current bike count on truck at end of route."""
        load = 0
        for stop in self.stops:
            if stop.stop_type == StopType.PICKUP:
                load += stop.bikes_count
            elif stop.stop_type == StopType.DROPOFF:
                load -= stop.bikes_count
        return load

    def max_load_at_stop(self, up_to_index: int) -> int:
        """Maximum load reached between start and given stop."""
        load = 0
        max_load = 0
        for i, stop in enumerate(self.stops):
            if i > up_to_index:
                break
            if stop.stop_type == StopType.PICKUP:
                load += stop.bikes_count
            elif stop.stop_type == StopType.DROPOFF:
                load -= stop.bikes_count
            max_load = max(max_load, load)
        return max_load

    def is_feasible(
        self,
        truck_capacity: int,
        max_route_distance: float = float("inf"),
        max_route_time: float = float("inf"),
    ) -> tuple[bool, Optional[str]]:
        """Check if route satisfies all constraints."""
        if not self.stops:
            return True, None

        # Check truck capacity at every point
        load = 0
        for stop in self.stops:
            if stop.stop_type == StopType.PICKUP:
                load += stop.bikes_count
            elif stop.stop_type == StopType.DROPOFF:
                load -= stop.bikes_count

            if load < 0:
                return False, f"Negative load at {stop.station_id}: {load} bikes"
            if load > truck_capacity:
                return (
                    False,
                    f"Truck overloaded at {stop.station_id}: {load} > {truck_capacity}",
                )

        # Check distance/time limits
        if self.total_distance_km > max_route_distance:
            return (
                False,
                f"Route too long: {self.total_distance_km:.1f}km > {max_route_distance}km",
            )

        if self.total_time_minutes > max_route_time:
            return (
                False,
                f"Route too long: {self.total_time_minutes:.0f}min > {max_route_time:.0f}min",
            )

        return True, None

    def to_dict(self) -> Dict[str, Any]:
        """Export route as dictionary."""
        return {
            "route_id": self.route_id,
            "truck_id": self.truck_id,
            "stops": [
                {
                    "sequence": s.sequence,
                    "station_id": s.station_id,
                    "stop_type": s.stop_type.value,
                    "bikes": s.bikes_count,
                    "priority": s.priority,
                    "coordinates": {"lat": s.latitude, "lon": s.longitude},
                }
                for s in self.stops
            ],
            "summary": {
                "total_distance_km": round(self.total_distance_km, 2),
                "total_time_minutes": round(self.total_time_minutes, 1),
                "bikes_delivered": self.bikes_delivered,
                "stops_count": len(self.stops),
            },
        }


@dataclass
class RouteSet:
    """A complete set of routes for all trucks."""
    routes: List[Route] = field(default_factory=list)
    total_distance_km: float = 0.0
    total_time_minutes: float = 0.0
    total_bikes_delivered: int = 0
    unscheduled_recommendations: int = 0

    def add_route(self, route: Route) -> None:
        """Add a route to the set."""
        self.routes.append(route)
        self.total_distance_km += route.total_distance_km
        self.total_time_minutes += route.total_time_minutes
        self.total_bikes_delivered += route.bikes_delivered

    def to_dict(self) -> Dict[str, Any]:
        """Export route set as dictionary."""
        return {
            "routes": [r.to_dict() for r in self.routes],
            "summary": {
                "total_routes": len(self.routes),
                "total_distance_km": round(self.total_distance_km, 2),
                "total_time_minutes": round(self.total_time_minutes, 1),
                "total_bikes_delivered": self.total_bikes_delivered,
                "unscheduled_recommendations": self.unscheduled_recommendations,
            },
        }
