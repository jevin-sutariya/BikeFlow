"""
Forecasting Algorithm Backtesting Framework

Evaluates forecasting algorithms against historical data using proper
time-series cross-validation (no future-data leakage).

Usage:
    from forecasting import get_backtester

    backtester = get_backtester(conn)
    results = backtester.evaluate_algorithm("rolling_average", config)
    print(f"MAE: {results.mae}, RMSE: {results.rmse}")
"""

from dataclasses import dataclass
from typing import Dict, List, Any, Tuple, Optional
from datetime import datetime, timedelta
import math
import time

from utils import get_logger
from agents.demand.strategies import get_forecaster, ForecastContext

logger = get_logger(__name__)


@dataclass
class BacktestResult:
    """Results from backtesting a single forecasting algorithm."""
    algorithm: str
    model_version: str
    test_period_start: datetime
    test_period_end: datetime
    total_forecasts: int
    successful_forecasts: int
    failed_forecasts: int

    # Accuracy metrics
    mae: float  # Mean Absolute Error
    rmse: float  # Root Mean Squared Error
    wape: Optional[float]  # Weighted Absolute Percentage Error
    smape: Optional[float]  # Symmetric Mean Absolute Percentage Error
    mape: Optional[float]  # Mean Absolute Percentage Error

    # Timing
    forecast_time_ms: float  # Average time per forecast
    total_time_ms: float  # Total execution time

    # Data quality
    avg_samples_used: float
    min_samples_used: int
    max_samples_used: int

    def to_dict(self) -> Dict[str, Any]:
        """Export results as dictionary."""
        return {
            "algorithm": self.algorithm,
            "model_version": self.model_version,
            "test_period": {
                "start": self.test_period_start.isoformat(),
                "end": self.test_period_end.isoformat(),
            },
            "accuracy": {
                "mae": round(self.mae, 4),
                "rmse": round(self.rmse, 4),
                "wape": round(self.wape, 4) if self.wape else None,
                "smape": round(self.smape, 4) if self.smape else None,
                "mape": round(self.mape, 4) if self.mape else None,
            },
            "coverage": {
                "total_forecasts": self.total_forecasts,
                "successful": self.successful_forecasts,
                "failed": self.failed_forecasts,
                "success_rate": round(
                    self.successful_forecasts / max(self.total_forecasts, 1) * 100, 2
                ),
            },
            "performance": {
                "forecast_time_ms": round(self.forecast_time_ms, 3),
                "total_time_ms": round(self.total_time_ms, 1),
            },
            "samples": {
                "average": round(self.avg_samples_used, 1),
                "min": self.min_samples_used,
                "max": self.max_samples_used,
            },
        }


class ForecastingBacktester:
    """
    Evaluates forecasting algorithms using historical data.

    Strategy:
    1. Split data into train and test periods chronologically
    2. For each test observation, use only data before it
    3. Run forecaster, compare with actual
    4. Calculate accuracy metrics (MAE, RMSE, WAPE, sMAPE)
    5. Report performance and timing

    **Important:** Time-series backtesting must respect chronological order.
    Never use future data when training models for past predictions.
    """

    def __init__(self, conn):
        """
        Initialize backtester with database connection.

        Args:
            conn: PostgreSQL database connection
        """
        self.conn = conn

    def evaluate_algorithm(
        self,
        algorithm_name: str,
        algorithm_config: Dict[str, Any],
        test_days: int = 7,
        min_history_days: int = 30,
    ) -> BacktestResult:
        """
        Backtest a forecasting algorithm on historical data.

        **Methodology:**
        1. Load historical metrics from database
        2. Split: oldest N days for training, last test_days for testing
        3. For each test observation, run forecaster using only prior data
        4. Compare forecast vs actual, calculate metrics
        5. Return comprehensive performance report

        Args:
            algorithm_name: Algorithm to test
            algorithm_config: Configuration for the algorithm
            test_days: Number of recent days to use as test set
            min_history_days: Minimum historical data required

        Returns:
            BacktestResult with accuracy, timing, and coverage metrics
        """
        logger.info(
            f"Starting backtest for {algorithm_name} "
            f"(test_days={test_days}, min_history={min_history_days})"
        )

        start_time = time.time()

        # Get forecaster
        try:
            forecaster = get_forecaster(algorithm_name, algorithm_config)
        except ValueError as e:
            logger.error(f"Invalid algorithm: {e}")
            raise

        # Load test data from database
        with self.conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    metric_id,
                    station_id,
                    bucket_start,
                    pickup_count,
                    return_count,
                    EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER
                        AS day_of_week,
                    EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                        AS hour_of_day
                FROM station_hourly_metrics
                WHERE bucket_start >= NOW() - INTERVAL '%d days'
                ORDER BY bucket_start
                """,
                ("America/New_York", "America/New_York", test_days + min_history_days),
            )

            all_metrics = cur.fetchall()

        if not all_metrics:
            logger.warning("No metrics available for backtesting")
            return BacktestResult(
                algorithm=algorithm_name,
                model_version="unknown",
                test_period_start=datetime.now(),
                test_period_end=datetime.now(),
                total_forecasts=0,
                successful_forecasts=0,
                failed_forecasts=0,
                mae=0.0,
                rmse=0.0,
                wape=None,
                smape=None,
                mape=None,
                forecast_time_ms=0.0,
                total_time_ms=0.0,
                avg_samples_used=0.0,
                min_samples_used=0,
                max_samples_used=0,
            )

        # Split into train and test
        split_index = len(all_metrics) - (test_days * 24)  # Rough estimate
        split_index = max(1, split_index)
        test_metrics = all_metrics[split_index:]

        logger.info(
            f"Using {len(all_metrics)} total metrics: "
            f"{split_index} for training, {len(test_metrics)} for testing"
        )

        # Backtest
        actual_values = []
        predicted_values = []
        samples_used_list = []
        forecast_times = []
        successful = 0
        failed = 0

        for i, (metric_id, station_id, bucket_start, pickup_count, return_count,
                dow, hour) in enumerate(test_metrics):

            # Get historical data for this station/dow/hour up to current time
            with self.conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        pickup_count,
                        return_count
                    FROM station_hourly_metrics
                    WHERE station_id = %s
                      AND EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                      AND EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                      AND bucket_start < %s
                    ORDER BY bucket_start
                    """,
                    ("America/New_York", "America/New_York", dow, hour, bucket_start),
                )
                history = cur.fetchall()

            if not history:
                failed += 1
                continue

            # Prepare historical arrays (only pickups and returns)
            historical_pickups = [row[0] for row in history]
            historical_returns = [row[1] for row in history]

            # Create forecast context
            context = ForecastContext(
                station_id=station_id,
                bucket_start=bucket_start,
                day_of_week=dow,
                hour_of_day=hour,
            )

            # Can this algorithm forecast with available data?
            can_forecast, reason = forecaster.can_forecast(len(historical_pickups), context)
            if not can_forecast:
                logger.debug(f"Cannot forecast for {station_id} at {bucket_start}: {reason}")
                failed += 1
                continue

            # Run forecast
            forecast_start = time.time()
            try:
                result = forecaster.forecast(
                    historical_pickups,
                    historical_returns,
                    context,
                )
                forecast_time = (time.time() - forecast_start) * 1000  # ms

                if result.expected_pickups is not None:
                    actual_values.append(pickup_count)
                    predicted_values.append(result.expected_pickups)
                    samples_used_list.append(result.samples_used)
                    forecast_times.append(forecast_time)
                    successful += 1
                else:
                    failed += 1
            except Exception as e:
                logger.warning(f"Forecast failed for {station_id}: {e}")
                failed += 1
                continue

        # Calculate metrics
        total_time = (time.time() - start_time) * 1000  # ms

        mae = self._calculate_mae(actual_values, predicted_values)
        rmse = self._calculate_rmse(actual_values, predicted_values)
        wape = self._calculate_wape(actual_values, predicted_values)
        smape = self._calculate_smape(actual_values, predicted_values)
        mape = self._calculate_mape(actual_values, predicted_values)

        avg_forecast_time = sum(forecast_times) / len(forecast_times) if forecast_times else 0
        avg_samples = sum(samples_used_list) / len(samples_used_list) if samples_used_list else 0
        min_samples = min(samples_used_list) if samples_used_list else 0
        max_samples = max(samples_used_list) if samples_used_list else 0

        result = BacktestResult(
            algorithm=algorithm_name,
            model_version=forecaster.model_version,
            test_period_start=test_metrics[0][2] if test_metrics else datetime.now(),
            test_period_end=test_metrics[-1][2] if test_metrics else datetime.now(),
            total_forecasts=len(test_metrics),
            successful_forecasts=successful,
            failed_forecasts=failed,
            mae=mae,
            rmse=rmse,
            wape=wape,
            smape=smape,
            mape=mape,
            forecast_time_ms=avg_forecast_time,
            total_time_ms=total_time,
            avg_samples_used=avg_samples,
            min_samples_used=min_samples,
            max_samples_used=max_samples,
        )

        logger.info(
            f"Backtest complete: {algorithm_name} - "
            f"MAE={result.mae:.2f}, RMSE={result.rmse:.2f}, "
            f"Success rate={result.successful_forecasts}/{result.total_forecasts}"
        )

        return result

    @staticmethod
    def _calculate_mae(actual: List[float], predicted: List[float]) -> float:
        """Mean Absolute Error."""
        if not actual:
            return 0.0
        return sum(abs(a - p) for a, p in zip(actual, predicted)) / len(actual)

    @staticmethod
    def _calculate_rmse(actual: List[float], predicted: List[float]) -> float:
        """Root Mean Squared Error."""
        if not actual:
            return 0.0
        mse = sum((a - p) ** 2 for a, p in zip(actual, predicted)) / len(actual)
        return math.sqrt(mse)

    @staticmethod
    def _calculate_wape(actual: List[float], predicted: List[float]) -> Optional[float]:
        """Weighted Absolute Percentage Error."""
        if not actual:
            return None
        total_actual = sum(actual)
        if total_actual == 0:
            return None
        return (
            sum(abs(a - p) for a, p in zip(actual, predicted)) / total_actual * 100
        )

    @staticmethod
    def _calculate_smape(actual: List[float], predicted: List[float]) -> Optional[float]:
        """Symmetric Mean Absolute Percentage Error."""
        if not actual:
            return None
        numerator = sum(
            abs(a - p) / (abs(a) + abs(p))
            for a, p in zip(actual, predicted)
            if (abs(a) + abs(p)) > 0
        )
        return 100 * numerator / len(actual)

    @staticmethod
    def _calculate_mape(actual: List[float], predicted: List[float]) -> Optional[float]:
        """Mean Absolute Percentage Error. Use with caution when actual=0."""
        if not actual:
            return None
        valid_errors = [
            abs(a - p) / max(abs(a), 1)
            for a, p in zip(actual, predicted)
            if a != 0
        ]
        if not valid_errors:
            return None
        return 100 * sum(valid_errors) / len(valid_errors)
