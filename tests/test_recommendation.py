"""Small pure-unit tests for the Recommendation Agent calculations."""

import unittest

from agents.recommendation.agent import RecommendationAgent


class RecommendationAgentTests(unittest.TestCase):
    def test_same_point_distance_is_zero(self):
        self.assertAlmostEqual(
            RecommendationAgent._haversine_km(40.7, -74.0, 40.7, -74.0),
            0.0,
            places=6,
        )

    def test_priority_bands(self):
        self.assertEqual(RecommendationAgent._priority(80), "high")
        self.assertEqual(RecommendationAgent._priority(60), "medium")
        self.assertEqual(RecommendationAgent._priority(30), "low")


    def test_flow_deviation_classifies_surplus_and_deficit(self):
        agent = RecommendationAgent(min_flow_pressure=2.0)
        common = {
            "latitude": 40.7,
            "longitude": -73.9,
            "pickup_count": 10,
            "return_count": 15,
            "net_flow": 5,
            "expected_pickups": 10.0,
            "expected_returns": 10.0,
        }
        source_row = {
            **common,
            "station_id": "SURPLUS",
            "metric_id": 11,
            "source_signal_count": 1,
            "target_signal_count": 0,
            "source_severity_weight": 3,
            "target_severity_weight": 0,
        }
        target_row = {
            **common,
            "station_id": "DEFICIT",
            "metric_id": 12,
            "net_flow": -5,
            "source_signal_count": 0,
            "target_signal_count": 1,
            "source_severity_weight": 0,
            "target_severity_weight": 2,
        }
        sources, targets = agent._find_candidates([source_row, target_row])
        self.assertEqual([row["station_id"] for row in sources], ["SURPLUS"])
        self.assertEqual([row["station_id"] for row in targets], ["DEFICIT"])

    def test_pair_is_selected_for_nearby_surplus_and_deficit(self):
        agent = RecommendationAgent(max_distance_km=2.0)
        source = {
            "station_id": "S1", "metric_id": 1, "latitude": 40.7000,
            "longitude": -73.9900, "available_bikes": 8.0,
            "severity_weight": 3, "flow_deviation": 8.0,
        }
        target = {
            "station_id": "T1", "metric_id": 2, "latitude": 40.7010,
            "longitude": -73.9900, "needed_bikes": 6.0,
            "severity_weight": 4,
        }
        all_pairs, selected = agent._rank_pairs([source], [target])
        self.assertEqual(len(all_pairs), 1)
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]["suggested_bike_count"], 6)

    def test_nearest_strategy_prefers_distance_over_weighted_priority(self):
        agent = RecommendationAgent(max_distance_km=2.0)
        source = {
            "station_id": "S", "metric_id": 1, "latitude": 40.7,
            "longitude": -73.99, "available_bikes": 10.0,
            "severity_weight": 2, "flow_deviation": 10.0,
        }
        near = {
            "station_id": "near", "metric_id": 2, "latitude": 40.701,
            "longitude": -73.99, "needed_bikes": 2.0, "severity_weight": 2,
        }
        far = {
            "station_id": "far", "metric_id": 3, "latitude": 40.705,
            "longitude": -73.99, "needed_bikes": 10.0, "severity_weight": 4,
        }
        _, weighted = agent._rank_pairs([source], [near, far])
        _, nearest = agent._rank_pairs(
            [source], [near, far], strategy="nearest_surplus"
        )
        self.assertEqual(weighted[0]["target"]["station_id"], "far")
        self.assertEqual(nearest[0]["target"]["station_id"], "near")


if __name__ == "__main__":
    unittest.main()
