"""Vehicle Routing Problem (VRP) solver for bike redistribution.

Implements multiple VRP solving strategies:
1. Greedy Nearest-Neighbor: Fast heuristic, good for real-time
2. Cluster-First Route-Second: Group nearby stations, optimize routes
3. Savings Algorithm: Classic VRP heuristic

No external dependencies - pure Python implementation.
"""

import math
from typing import List, Dict, Tuple, Optional, Any
from dataclasses import dataclass
from enum import Enum

from agents.routing.routes import Route, RouteSet, Stop, StopType


class VRPAlgorithm(Enum):
    """VRP solving algorithms available."""
    GREEDY = "greedy_nearest_neighbor"
    CLUSTER = "cluster_first_route_second"
    SAVINGS = "clarke_wright_savings"


@dataclass
class VRPConstraints:
    """Constraints for the VRP problem."""
    truck_capacity: int = 100
    max_route_distance_km: float = 50.0
    max_route_time_minutes: float = 480.0  # 8 hours
    truck_speed_kmh: float = 20.0
    stop_time_minutes: float = 5.0


class VRPSolver:
    """Solve Vehicle Routing Problem for bike redistribution."""

    def __init__(
        self,
        algorithm: VRPAlgorithm = VRPAlgorithm.GREEDY,
        constraints: VRPConstraints = VRPConstraints(),
    ):
        """Initialize VRP solver.

        Args:
            algorithm: VRP solving algorithm to use
            constraints: Problem constraints
        """
        self.algorithm = algorithm
        self.constraints = constraints
        self.depot = None  # Truck starting location (can be None for depot-less)

    @staticmethod
    def _haversine_km(
        lat1: float, lon1: float, lat2: float, lon2: float
    ) -> float:
        """Calculate great-circle distance between two points (km)."""
        earth_radius_km = 6371.0088
        phi1 = math.radians(lat1)
        phi2 = math.radians(lat2)
        delta_phi = math.radians(lat2 - lat1)
        delta_lambda = math.radians(lon2 - lon1)

        a = (
            math.sin(delta_phi / 2) ** 2
            + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
        )
        return 2 * earth_radius_km * math.asin(min(1.0, math.sqrt(a)))

    def solve(self, recommendations: List[Dict[str, Any]]) -> RouteSet:
        """Solve VRP and generate truck routes.

        Args:
            recommendations: List of recommendation dicts from Phase 5
                Each recommendation has: source_station_id, target_station_id,
                suggested_bike_count, source_lat, source_lon, target_lat, target_lon,
                priority, etc.

        Returns:
            RouteSet with optimized truck routes
        """
        if not recommendations:
            return RouteSet()

        # Convert recommendations to stops
        stops = self._build_stops(recommendations)

        # Solve based on algorithm
        if self.algorithm == VRPAlgorithm.GREEDY:
            route_set = self._solve_greedy(stops)
        elif self.algorithm == VRPAlgorithm.CLUSTER:
            route_set = self._solve_cluster_first(stops)
        elif self.algorithm == VRPAlgorithm.SAVINGS:
            route_set = self._solve_savings(stops)
        else:
            route_set = self._solve_greedy(stops)

        # Calculate distances and times
        self._compute_route_metrics(route_set)

        # Count unscheduled
        scheduled_stations = set()
        for route in route_set.routes:
            for stop in route.stops:
                scheduled_stations.add(stop.station_id)

        all_stations = {rec["target_station_id"] for rec in recommendations}
        route_set.unscheduled_recommendations = len(
            all_stations - scheduled_stations
        )

        return route_set

    def _build_stops(self, recommendations: List[Dict[str, Any]]) -> List[Stop]:
        """Convert recommendations to stops."""
        stops = []

        # Group by recommendation to handle source/target pairs
        for rec in recommendations:
            source_id = rec["source_station_id"]
            target_id = rec["target_station_id"]
            bikes = rec["suggested_bike_count"]
            priority = rec.get("priority", "medium")

            # Source: pickup
            stops.append(
                Stop(
                    station_id=source_id,
                    stop_type=StopType.PICKUP,
                    bikes_count=bikes,
                    latitude=rec["source_lat"],
                    longitude=rec["source_lon"],
                    priority=priority,
                    recommendation_id=rec.get("recommendation_id"),
                )
            )

            # Target: dropoff
            stops.append(
                Stop(
                    station_id=target_id,
                    stop_type=StopType.DROPOFF,
                    bikes_count=bikes,
                    latitude=rec["target_lat"],
                    longitude=rec["target_lon"],
                    priority=priority,
                    recommendation_id=rec.get("recommendation_id"),
                )
            )

        return stops

    def _solve_greedy(self, stops: List[Stop]) -> RouteSet:
        """Greedy nearest-neighbor algorithm.

        Builds routes by repeatedly:
        1. Starting a new route with highest-priority unscheduled stop
        2. Adding nearest feasible stops until capacity/distance limit
        3. Repeating until all stops scheduled
        """
        route_set = RouteSet()
        unscheduled = set(range(len(stops)))
        route_id = 1

        while unscheduled:
            # Start new route with highest priority stop
            start_idx = max(
                unscheduled,
                key=lambda i: self._priority_score(stops[i].priority),
            )
            route = Route(route_id=route_id, truck_id=f"truck_{route_id}")
            route_id += 1

            current_load = 0
            current_lat, current_lon = stops[start_idx].latitude, stops[start_idx].longitude

            # Add first stop
            route.add_stop(stops[start_idx])
            if stops[start_idx].stop_type == StopType.PICKUP:
                current_load += stops[start_idx].bikes_count
            else:
                current_load -= stops[start_idx].bikes_count
            route.bikes_delivered += stops[start_idx].bikes_count
            unscheduled.remove(start_idx)

            # Greedily add nearest feasible stops
            while unscheduled:
                # Find nearest unscheduled stop that fits
                best_idx = None
                best_distance = float("inf")

                for idx in unscheduled:
                    stop = stops[idx]

                    # Check if adding this stop would exceed capacity
                    temp_load = current_load
                    if stop.stop_type == StopType.PICKUP:
                        temp_load += stop.bikes_count
                    else:
                        temp_load -= stop.bikes_count

                    if (
                        temp_load < 0 or temp_load > self.constraints.truck_capacity
                    ):
                        continue

                    # Calculate distance
                    distance = self._haversine_km(
                        current_lat, current_lon, stop.latitude, stop.longitude
                    )

                    # Check if adding this stop would exceed distance limit
                    # (approximate: add return to depot)
                    total_distance = route.total_distance_km + 2 * distance
                    if total_distance > self.constraints.max_route_distance_km:
                        continue

                    # This stop is feasible
                    if distance < best_distance:
                        best_idx = idx
                        best_distance = distance

                if best_idx is None:
                    break  # No more feasible stops

                # Add best stop
                stop = stops[best_idx]
                route.add_stop(stop)
                route.total_distance_km += best_distance
                current_lat, current_lon = stop.latitude, stop.longitude
                if stop.stop_type == StopType.PICKUP:
                    current_load += stop.bikes_count
                else:
                    current_load -= stop.bikes_count
                route.bikes_delivered += stop.bikes_count
                unscheduled.remove(best_idx)

            # Finalize route
            if route.stops:
                route_set.add_route(route)

        return route_set

    def _solve_cluster_first(self, stops: List[Stop]) -> RouteSet:
        """Cluster-first route-second algorithm.

        1. Cluster nearby stations
        2. Solve route within each cluster
        3. Merge routes if beneficial

        For Phase 6, simplified: use geographic clustering
        """
        # For Phase 6 MVP: fall back to greedy
        # Phase 6+ can implement actual clustering
        return self._solve_greedy(stops)

    def _solve_savings(self, stops: List[Stop]) -> RouteSet:
        """Clarke-Wright Savings algorithm.

        Classic VRP heuristic:
        1. Start with individual routes (each pair pickup/dropoff)
        2. Compute savings for merging routes
        3. Merge high-savings routes

        For Phase 6 MVP: fall back to greedy
        Phase 6+ can implement actual savings algorithm
        """
        # For Phase 6 MVP: fall back to greedy
        return self._solve_greedy(stops)

    def _compute_route_metrics(self, route_set: RouteSet) -> None:
        """Calculate total distance and time for each route."""
        for route in route_set.routes:
            if not route.stops:
                continue

            total_distance = 0.0
            prev_lat, prev_lon = route.stops[0].latitude, route.stops[0].longitude

            for stop in route.stops[1:]:
                distance = self._haversine_km(
                    prev_lat, prev_lon, stop.latitude, stop.longitude
                )
                total_distance += distance
                prev_lat, prev_lon = stop.latitude, stop.longitude

            # Add return to depot (approximate)
            route.total_distance_km = total_distance

            # Calculate time: distance/speed + stop times
            travel_time = (total_distance / self.constraints.truck_speed_kmh) * 60
            stop_times = len(route.stops) * self.constraints.stop_time_minutes
            route.total_time_minutes = travel_time + stop_times

    @staticmethod
    def _priority_score(priority: str) -> int:
        """Convert priority string to numeric score."""
        scores = {"low": 1, "medium": 2, "high": 3}
        return scores.get(priority, 2)
