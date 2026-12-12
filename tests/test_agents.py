"""Tests for availability-based agent selection."""

import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from agents.anomaly.agent import AnomalyDetectionAgent
from agents.anomaly.strategies import get_detector
from agents.demand.agent import DemandAnalysisAgent
from config.manager import ConfigManager


class AdaptiveAgentTests(unittest.TestCase):
    def test_auto_options_can_be_enabled_from_environment(self):
        config = ConfigManager()
        with patch.dict("os.environ", {
            "DEMAND_FORECASTING_ALGORITHM": "auto",
            "ANOMALY_ALGORITHM": "dynamic",
            "RECOMMENDATION_STRATEGY": "auto",
        }):
            config._load_from_env()
        config.demand.validate()
        config.anomaly.validate()
        config.recommendation.validate()
        self.assertEqual(config.demand.forecasting_algorithm, "auto")
        self.assertEqual(config.anomaly.anomaly_algorithm, "dynamic")
        self.assertEqual(config.recommendation.recommendation_strategy, "auto")

    def test_auto_demand_uses_only_prior_observations(self):
        agent = DemandAnalysisAgent({
            "forecasting_algorithm": "auto",
            "min_baseline_samples": 3,
            "rolling_window_days": 7,
        })

        class Cursor:
            def __init__(self, rows):
                self.rows = rows
                self.updates = []

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def execute(self, query, params):
                if "UPDATE station_hourly_metrics" in query:
                    self.updates.append(params)

            def fetchall(self):
                return self.rows

        class Connection:
            def __init__(self, rows):
                self.cur = Cursor(rows)

            def cursor(self):
                return self.cur

        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = [(i, start + timedelta(days=7 * i), i, i) for i in range(23)]

        def run(data):
            conn = Connection(data)
            metrics = {"records_updated": 0, "records_skipped": 0,
                       "algorithm_distribution": {}}
            agent._process_group(conn, "station", 4, 12, len(data), metrics)
            return conn.cur.updates, metrics

        short_updates, _ = run(rows[:10])
        updates, metrics = run(rows)
        self.assertEqual(short_updates, updates[:len(short_updates)])
        self.assertEqual(set(update[2] for update in updates), {"auto"})
        self.assertEqual(metrics["algorithm_distribution"], {
            "historical_mean": 4, "rolling_average": 14, "ewma": 2
        })

    def test_dynamic_anomaly_handles_sparse_and_zero_dispersion_history(self):
        agent = AnomalyDetectionAgent({"anomaly_algorithm": "dynamic"})
        detectors = {
            name: get_detector(name, {})
            for name in ("relative_deviation", "z_score", "mad")
        }
        cases = [
            ([1] * 9, "relative_deviation"),
            ([1] * 12, "relative_deviation"),
            ([1, 2] * 6, "z_score"),
            ([1, 2] * 10, "mad"),
            ([1] * 19 + [2], "z_score"),
        ]
        for history, expected in cases:
            with self.subTest(expected=expected, samples=len(history)):
                name, _ = agent._select_detector(detectors, history)
                self.assertEqual(name, expected)