"""
BikeFlow Recommendation Feasibility and Alternatives

Handles:
- Feasibility validation (can we actually do this transfer?)
- Nearby station alternatives (if A is empty, suggest B nearby)
- Safety reserve enforcement
- Real-time status integration (Later phase)

Usage:
    from agents.recommendation.feasibility import FeasibilityChecker

    checker = FeasibilityChecker(config)

    # Validate transfer is possible
    is_feasible = checker.validate_transfer(
        source_available=20,
        source_reserve=5,
        target_capacity=30,
        target_current=28,
        transfer_quantity=10
    )

    # Find nearby alternatives
    alternatives = checker.find_nearby_alternatives(
        station_id="123",
        latitude=40.7,
        longitude=-73.9,
        nearby_stations=[...],
        max_distance_km=1.0
    )
"""

from dataclasses import dataclass
from typing import List, Dict, Any, Optional
import math


@dataclass
class TransferFeasibility:
    """Result of feasibility check."""
    is_feasible: bool
    reason: str
    source_available_after: float  # Bikes remaining at source
    target_full_after: float  # Docks filled at target


@dataclass
class NearbyAlternative:
    """Nearby station as an alternative."""
    station_id: str
    distance_km: float
    available_bikes: int
    available_docks: int
    priority_score: float
    recommendation: str  # e.g., "Use this station instead"


class FeasibilityChecker:
    """
    Validates recommendation feasibility and finds alternatives.

    Prevents recommending transfers that are impossible due to:
    - Insufficient bikes at source
    - Target already full
    - Inadequate safety reserves
    - Trucks unable to access
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize feasibility checker.

        Args:
            config: Configuration with constraints
        """
        self.config = config
        self.min_source_reserve = config.get("min_source_reserve", 5)
        self.max_target_occupancy = config.get("max_target_occupancy", 0.95)
        self.truck_capacity = config.get("truck_capacity", 100)

    def validate_transfer(
        self,
        source_available: float,
        source_reserve: float,
        target_capacity: float,
        target_current: float,
        transfer_quantity: float,
    ) -> TransferFeasibility:
        """
        Validate that a transfer is feasible.

        **Checks:**
        1. Source has enough bikes (available - reserve >= transfer)
        2. Transfer doesn't exceed truck capacity
        3. Target has space (current + transfer <= capacity)
        4. Target stays below max occupancy

        Args:
            source_available: Bikes available at source
            source_reserve: Minimum bikes to keep at source
            target_capacity: Total docks at target
            target_current: Bikes currently at target
            transfer_quantity: Bikes to transfer

        Returns:
            TransferFeasibility with result and reason
        """
        # Check source has enough bikes (after reserve)
        source_available_after = source_available - transfer_quantity
        if source_available_after < source_reserve:
            return TransferFeasibility(
                is_feasible=False,
                reason=f"Source would drop below reserve ({source_available_after:.0f} < {source_reserve})",
                source_available_after=source_available_after,
                target_full_after=target_current + transfer_quantity,
            )

        # Check truck capacity
        if transfer_quantity > self.truck_capacity:
            return TransferFeasibility(
                is_feasible=False,
                reason=f"Transfer exceeds truck capacity ({transfer_quantity:.0f} > {self.truck_capacity})",
                source_available_after=source_available_after,
                target_full_after=target_current + transfer_quantity,
            )

        # Check target has space
        target_full_after = target_current + transfer_quantity
        if target_full_after > target_capacity:
            return TransferFeasibility(
                is_feasible=False,
                reason=f"Target would overflow ({target_full_after:.0f} > {target_capacity})",
                source_available_after=source_available_after,
                target_full_after=target_full_after,
            )

        # Check target occupancy
        occupancy_after = target_full_after / max(target_capacity, 1)
        if occupancy_after > self.max_target_occupancy:
            return TransferFeasibility(
                is_feasible=False,
                reason=f"Target occupancy too high ({occupancy_after:.1%} > {self.max_target_occupancy:.1%})",
                source_available_after=source_available_after,
                target_full_after=target_full_after,
            )

        # All checks passed
        return TransferFeasibility(
            is_feasible=True,
            reason="Feasible transfer",
            source_available_after=source_available_after,
            target_full_after=target_full_after,
        )

    def find_nearby_alternatives(
        self,
        station_id: str,
        latitude: float,
        longitude: float,
        nearby_stations: List[Dict[str, Any]],
        max_distance_km: float = 1.0,
        min_available_bikes: int = 5,
    ) -> List[NearbyAlternative]:
        """
        Find nearby stations as alternatives to a problematic station.

        **Use case:**
        - If Station A is empty and we're recommending it, check if B nearby has bikes
        - Suggest B instead to riders, or prioritize A less urgently

        Args:
            station_id: Station in question
            latitude: Station latitude
            longitude: Station longitude
            nearby_stations: List of dicts with:
                - station_id, latitude, longitude
                - available_bikes, capacity
                - priority_score (from priority calculator)
            max_distance_km: Maximum distance to consider
            min_available_bikes: Minimum bikes to be useful

        Returns:
            List of nearby alternatives, closest first
        """
        alternatives = []

        for nearby in nearby_stations:
            if nearby["station_id"] == station_id:
                continue  # Skip self

            distance = self._haversine(
                latitude,
                longitude,
                nearby["latitude"],
                nearby["longitude"],
            )

            if distance > max_distance_km:
                continue  # Too far

            if nearby.get("available_bikes", 0) < min_available_bikes:
                continue  # Not enough bikes

            # Calculate recommendation strength
            available_bikes = nearby.get("available_bikes", 0)
            available_docks = nearby.get("available_docks", 0)

            # Recommendation based on what the original station needed
            if nearby.get("available_bikes", 0) > 0:
                recommendation = (
                    f"Alternative with {available_bikes} bikes, "
                    f"{distance:.2f}km away"
                )
            else:
                recommendation = None
                continue

            alternatives.append(
                NearbyAlternative(
                    station_id=nearby["station_id"],
                    distance_km=distance,
                    available_bikes=available_bikes,
                    available_docks=available_docks,
                    priority_score=nearby.get("priority_score", 0),
                    recommendation=recommendation,
                )
            )

        # Sort by distance (closest first)
        alternatives.sort(key=lambda x: x.distance_km)
        return alternatives

    @staticmethod
    def _haversine(
        lat1: float,
        lon1: float,
        lat2: float,
        lon2: float,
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