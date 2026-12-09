"""Feasibility checks and nearest-next ordering for accepted recommendations."""

from math import ceil
from typing import Any

from utils.geo import haversine_distance


def plan_recommendation_route(
    recommendations: list[dict[str, Any]],
    starting_station: dict[str, Any],
    truck_capacity: int,
    max_distance_km: float = 50.0,
    truck_speed_kmh: float = 20.0,
    stop_time_minutes: float = 5.0,
) -> dict[str, Any]:
    """Order pickup/dropoff pairs from a real selected starting station."""
    if not recommendations:
        raise ValueError("Select at least one approved recommendation")
    if truck_capacity <= 0 or truck_speed_kmh <= 0:
        raise ValueError("Truck capacity and speed must be positive")

    pending = []
    for recommendation in recommendations:
        bikes = recommendation.get("suggested_bike_count")
        if bikes is None or bikes <= 0:
            raise ValueError(
                f"Recommendation {recommendation['recommendation_id']} has no valid bike count"
            )
        if bikes > truck_capacity:
            raise ValueError(
                f"Recommendation {recommendation['recommendation_id']} requires "
                f"{bikes} bikes, exceeding truck capacity {truck_capacity}"
            )
        for prefix in ("source", "target"):
            if (
                recommendation.get(f"{prefix}_latitude") is None
                or recommendation.get(f"{prefix}_longitude") is None
            ):
                raise ValueError(
                    f"Recommendation {recommendation['recommendation_id']} "
                    f"has no {prefix} station coordinates"
                )
        pending.append(recommendation)

    current_lat = starting_station["latitude"]
    current_lon = starting_station["longitude"]
    distance_km = 0.0
    stops = []
    total_bikes = 0
    route_recommendation_ids = []

    while pending:
        recommendation = min(
            pending,
            key=lambda item: (
                haversine_distance(
                    current_lat,
                    current_lon,
                    item["source_latitude"],
                    item["source_longitude"],
                ),
                -(item.get("priority_score") or 0),
                item["recommendation_id"],
            ),
        )
        pending.remove(recommendation)
        route_recommendation_ids.append(recommendation["recommendation_id"])

        source_distance = haversine_distance(
            current_lat,
            current_lon,
            recommendation["source_latitude"],
            recommendation["source_longitude"],
        )
        pair_distance = haversine_distance(
            recommendation["source_latitude"],
            recommendation["source_longitude"],
            recommendation["target_latitude"],
            recommendation["target_longitude"],
        )
        distance_km += source_distance + pair_distance
        if distance_km > max_distance_km:
            raise ValueError(
                f"Route distance {distance_km:.1f} km exceeds the "
                f"{max_distance_km:.1f} km limit; split the recommendations"
            )

        bikes = recommendation["suggested_bike_count"]
        total_bikes += bikes
        stops.extend(
            [
                {
                    "station_id": recommendation["source_station_id"],
                    "station_name": recommendation["source_station_name"],
                    "latitude": recommendation["source_latitude"],
                    "longitude": recommendation["source_longitude"],
                    "stop_type": "pickup",
                    "planned_bikes": bikes,
                },
                {
                    "station_id": recommendation["target_station_id"],
                    "station_name": recommendation["target_station_name"],
                    "latitude": recommendation["target_latitude"],
                    "longitude": recommendation["target_longitude"],
                    "stop_type": "dropoff",
                    "planned_bikes": bikes,
                },
            ]
        )
        current_lat = recommendation["target_latitude"]
        current_lon = recommendation["target_longitude"]

    estimated_time = ceil(
        (distance_km / truck_speed_kmh) * 60 + len(stops) * stop_time_minutes
    )
    return {
        "stops": stops,
        "total_distance_km": round(distance_km, 2),
        "estimated_time_minutes": estimated_time,
        "total_bikes": total_bikes,
        "recommendation_ids": route_recommendation_ids,
        "algorithm": "nearest-next recommendation pair",
        "distance_scope": "from selected start through stops; return leg excluded",
        "truck_capacity": truck_capacity,
    }
