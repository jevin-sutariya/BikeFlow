import pytest

from api.route_planner import plan_recommendation_route


def _recommendation(recommendation_id, source_lat, source_lon, target_lat, target_lon, bikes=6):
    return {
        "recommendation_id": recommendation_id,
        "source_station_id": f"source-{recommendation_id}",
        "source_station_name": f"Source {recommendation_id}",
        "source_latitude": source_lat,
        "source_longitude": source_lon,
        "target_station_id": f"target-{recommendation_id}",
        "target_station_name": f"Target {recommendation_id}",
        "target_latitude": target_lat,
        "target_longitude": target_lon,
        "suggested_bike_count": bikes,
        "priority_score": 0.5,
    }


def test_route_uses_actual_start_and_pairs_pickup_before_dropoff():
    plan = plan_recommendation_route(
        [
            _recommendation(1, 40.01, -73.99, 40.02, -73.99),
            _recommendation(2, 40.001, -73.99, 40.003, -73.99),
        ],
        {"latitude": 40.0, "longitude": -73.99},
        truck_capacity=10,
    )

    assert plan["recommendation_ids"] == [2, 1]
    assert [stop["stop_type"] for stop in plan["stops"]] == [
        "pickup",
        "dropoff",
        "pickup",
        "dropoff",
    ]
    assert plan["total_distance_km"] > 0


def test_route_rejects_recommendation_over_truck_capacity():
    with pytest.raises(ValueError, match="exceeding truck capacity"):
        plan_recommendation_route(
            [_recommendation(1, 40.0, -73.99, 40.01, -73.99, bikes=11)],
            {"latitude": 40.0, "longitude": -73.99},
            truck_capacity=10,
        )


def test_route_rejects_distance_over_configured_limit():
    with pytest.raises(ValueError, match="exceeds the"):
        plan_recommendation_route(
            [_recommendation(1, 41.0, -73.99, 41.1, -73.99)],
            {"latitude": 40.0, "longitude": -73.99},
            truck_capacity=10,
            max_distance_km=1,
        )
