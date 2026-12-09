"""
Unit Tests for Forecasting Algorithms

Tests verify that each forecasting algorithm:
- Correctly calculates expected values
- Handles edge cases (empty data, single observation)
- Respects minimum sample requirements
- Avoids future-data leakage
- Provides consistent results

Usage:
    python -m pytest tests/test_forecasting.py -v
    python -m unittest tests.test_forecasting
"""

import unittest
from datetime import datetime

from agents.demand import (
    get_forecaster,
    ForecastContext,
    HistoricalMeanForecaster,
    RollingAverageForecaster,
    EWMAForecaster,
    SeasonalForecaster,
)


class TestHistoricalMeanForecaster(unittest.TestCase):
    """Tests for historical mean forecaster."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = {"min_samples": 3}
        self.forecaster = HistoricalMeanForecaster(self.config)
        self.context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,  # Wednesday
            hour_of_day=9,
        )

    def test_can_forecast_sufficient_data(self):
        """Test that forecaster accepts sufficient data."""
        can_forecast, reason = self.forecaster.can_forecast(5, self.context)
        self.assertTrue(can_forecast)
        self.assertIsNone(reason)

    def test_cannot_forecast_insufficient_data(self):
        """Test that forecaster rejects insufficient data."""
        can_forecast, reason = self.forecaster.can_forecast(2, self.context)
        self.assertFalse(can_forecast)
        self.assertIsNotNone(reason)
        self.assertIn("3", reason)
        self.assertIn("2", reason)
        self.assertIn("samples", reason.lower())

    def test_forecast_with_exact_minimum(self):
        """Test forecast with exactly minimum samples."""
        pickups = [4.0, 6.0, 8.0]
        returns = [3.0, 5.0, 7.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        self.assertIsNotNone(result.expected_pickups)
        self.assertIsNotNone(result.expected_returns)
        self.assertAlmostEqual(result.expected_pickups, 6.0)
        self.assertAlmostEqual(result.expected_returns, 5.0)
        self.assertEqual(result.samples_used, 3)

    def test_forecast_with_extra_data(self):
        """Test that all observations are used (not just recent)."""
        pickups = [2.0, 4.0, 6.0, 8.0, 10.0]
        returns = [1.0, 2.0, 3.0, 4.0, 5.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        # Mean should include all values
        self.assertAlmostEqual(result.expected_pickups, 6.0)
        self.assertAlmostEqual(result.expected_returns, 3.0)
        self.assertEqual(result.samples_used, 5)

    def test_forecast_with_insufficient_data(self):
        """Test that forecast returns None with insufficient data."""
        pickups = [4.0]
        returns = [3.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        self.assertIsNone(result.expected_pickups)
        self.assertIsNone(result.expected_returns)

    def test_algorithm_name(self):
        """Test that algorithm name is set correctly."""
        self.assertEqual(self.forecaster.name, "HistoricalMeanForecaster")

    def test_metadata_has_min_samples(self):
        """Test that metadata includes min_samples config."""
        metadata = self.forecaster.get_metadata()
        self.assertEqual(metadata["min_samples"], 3)
        self.assertEqual(metadata["algorithm"], "historical_mean")

    def test_handles_zero_values(self):
        """Test forecasting with zero pickup/return values."""
        pickups = [0.0, 0.0, 1.0]
        returns = [0.0, 0.0, 0.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        self.assertAlmostEqual(result.expected_pickups, 1.0 / 3)
        self.assertAlmostEqual(result.expected_returns, 0.0)


class TestRollingAverageForecaster(unittest.TestCase):
    """Tests for rolling average forecaster."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = {"min_samples": 2, "window_days": 7}
        self.forecaster = RollingAverageForecaster(self.config)
        self.context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

    def test_can_forecast_with_minimum(self):
        """Test forecaster accepts minimum observations."""
        can_forecast, reason = self.forecaster.can_forecast(2, self.context)
        self.assertTrue(can_forecast)

    def test_window_respects_size(self):
        """Test that rolling average uses recent observations."""
        # 10 observations, window=7
        pickups = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
        returns = [1.0] * 10

        result = self.forecaster.forecast(pickups, returns, self.context)

        # Should average last 7: [4,5,6,7,8,9,10]
        # Average = (4+5+6+7+8+9+10) / 7 = 49/7 = 7.0
        self.assertAlmostEqual(result.expected_pickups, 7.0)
        self.assertEqual(result.samples_used, 7)

    def test_window_smaller_than_data(self):
        """Test that window is capped by available data."""
        pickups = [1.0, 2.0, 3.0]  # Only 3 observations
        returns = [1.0, 1.0, 1.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        # Should use all 3, not 7
        self.assertAlmostEqual(result.expected_pickups, 2.0)
        self.assertEqual(result.samples_used, 3)


class TestEWMAForecaster(unittest.TestCase):
    """Tests for Exponentially Weighted Moving Average forecaster."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = {"alpha": 0.2}
        self.forecaster = EWMAForecaster(self.config)
        self.context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

    def test_can_forecast_with_one_sample(self):
        """Test that EWMA can forecast with minimal data."""
        can_forecast, reason = self.forecaster.can_forecast(1, self.context)
        self.assertTrue(can_forecast)

    def test_ewma_uses_recent_value(self):
        """Test that EWMA smooths observations in chronological order."""
        pickups = [5.0, 10.0, 15.0]
        returns = [1.0, 2.0, 3.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        # Starting from the first value, apply alpha=0.2 to each later value.
        self.assertAlmostEqual(result.expected_pickups, 7.8)
        self.assertAlmostEqual(result.expected_returns, 1.56)

    def test_confidence_interval_based_on_alpha(self):
        """Test that confidence intervals use alpha parameter."""
        pickups = [10.0]
        returns = [5.0]

        result = self.forecaster.forecast(pickups, returns, self.context)

        # Confidence should be +/- alpha
        expected = 10.0
        lower = expected * (1 - 0.2)
        upper = expected * (1 + 0.2)

        self.assertAlmostEqual(result.confidence_lower, lower)
        self.assertAlmostEqual(result.confidence_upper, upper)


class TestSeasonalForecaster(unittest.TestCase):
    """Tests for seasonal forecaster."""

    def setUp(self):
        """Set up test fixtures."""
        self.config = {"min_samples": 21, "period": 7}
        self.forecaster = SeasonalForecaster(self.config)
        self.context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

    def test_cannot_forecast_insufficient_data(self):
        """Test that seasonal needs substantial data."""
        can_forecast, reason = self.forecaster.can_forecast(10, self.context)
        self.assertFalse(can_forecast)
        self.assertIn("21", reason)  # Should mention min samples

    def test_can_forecast_sufficient_data(self):
        """Test that seasonal forecasts with 3+ weeks."""
        can_forecast, reason = self.forecaster.can_forecast(21, self.context)
        self.assertTrue(can_forecast)

    def test_seasonal_with_minimum_data(self):
        """Test seasonal forecast with exactly minimum data."""
        # 21 observations
        pickups = [float(i) for i in range(1, 22)]
        returns = [float(i) * 0.5 for i in range(1, 22)]

        result = self.forecaster.forecast(pickups, returns, self.context)

        self.assertIsNotNone(result.expected_pickups)
        self.assertIsNotNone(result.expected_returns)
        self.assertEqual(result.samples_used, 21)


class TestForecastingFactory(unittest.TestCase):
    """Tests for the get_forecaster factory function."""

    def test_get_historical_mean(self):
        """Test getting historical mean forecaster."""
        config = {"min_samples": 3}
        forecaster = get_forecaster("historical_mean", config)
        self.assertIsInstance(forecaster, HistoricalMeanForecaster)

    def test_get_rolling_average(self):
        """Test getting rolling average forecaster."""
        config = {"window_days": 7}
        forecaster = get_forecaster("rolling_average", config)
        self.assertIsInstance(forecaster, RollingAverageForecaster)

    def test_get_ewma(self):
        """Test getting EWMA forecaster."""
        config = {"alpha": 0.2}
        forecaster = get_forecaster("ewma", config)
        self.assertIsInstance(forecaster, EWMAForecaster)

    def test_get_seasonal(self):
        """Test getting seasonal forecaster."""
        config = {"period": 7}
        forecaster = get_forecaster("seasonal", config)
        self.assertIsInstance(forecaster, SeasonalForecaster)

    def test_invalid_algorithm_raises_error(self):
        """Test that invalid algorithm name raises ValueError."""
        with self.assertRaises(ValueError):
            get_forecaster("unknown_algorithm", {})

    def test_error_message_includes_available(self):
        """Test that error message lists available algorithms."""
        with self.assertRaises(ValueError) as context:
            get_forecaster("bad_algorithm", {})

        error_msg = str(context.exception)
        self.assertIn("historical_mean", error_msg)
        self.assertIn("rolling_average", error_msg)


class TestForecastingEdgeCases(unittest.TestCase):
    """Tests for edge cases across all forecasters."""

    def test_empty_historical_data(self):
        """Test that forecasters handle empty input gracefully."""
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        forecasters = [
            (get_forecaster("historical_mean", {"min_samples": 3}), False),
            (get_forecaster("rolling_average", {"min_samples": 2}), False),
            (get_forecaster("ewma", {}), False),
        ]

        for forecaster, should_forecast in forecasters:
            can_forecast, reason = forecaster.can_forecast(0, context)
            self.assertEqual(can_forecast, should_forecast)

    def test_single_extreme_value(self):
        """Test forecasters with single extreme outlier."""
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        # Extreme value: 1000x normal
        pickups = [5.0, 5.0, 5000.0]
        returns = [3.0, 3.0, 3000.0]

        forecaster = get_forecaster("historical_mean", {"min_samples": 3})
        result = forecaster.forecast(pickups, returns, context)

        # Historical mean will be affected by outlier
        expected_pickups = (5 + 5 + 5000) / 3
        self.assertAlmostEqual(result.expected_pickups, expected_pickups)

    def test_all_zero_values(self):
        """Test forecasting when all values are zero."""
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        pickups = [0.0, 0.0, 0.0]
        returns = [0.0, 0.0, 0.0]

        forecaster = get_forecaster("historical_mean", {"min_samples": 3})
        result = forecaster.forecast(pickups, returns, context)

        self.assertAlmostEqual(result.expected_pickups, 0.0)
        self.assertAlmostEqual(result.expected_returns, 0.0)

    def test_very_large_values(self):
        """Test forecasting with large numbers."""
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        pickups = [1e6, 2e6, 3e6]
        returns = [5e5, 1e6, 1.5e6]

        forecaster = get_forecaster("historical_mean", {"min_samples": 3})
        result = forecaster.forecast(pickups, returns, context)

        self.assertAlmostEqual(result.expected_pickups, 2e6, places=-5)
        self.assertAlmostEqual(result.expected_returns, 1e6, places=-5)


if __name__ == "__main__":
    unittest.main()
