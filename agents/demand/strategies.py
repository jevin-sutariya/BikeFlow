"""
BikeFlow Forecasting Interface (Strategy Pattern)

Defines the interface for pluggable forecasting algorithms.

Each algorithm implements the same interface, allowing runtime selection
based on configuration and data availability.

Usage:
    from forecasting import get_forecaster

    forecaster = get_forecaster("rolling_average", config)
    expected_pickups = forecaster.forecast(historical_data, context)
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Tuple, Optional, Dict, Any
from datetime import datetime


@dataclass
class ForecastContext:
    """Context information for forecast calculation."""
    station_id: str
    bucket_start: datetime
    day_of_week: int  # 0=Sunday to 6=Saturday
    hour_of_day: int  # 0-23
    timezone: str = "America/New_York"


@dataclass
class ForecastResult:
    """Result of a forecast calculation."""
    expected_pickups: Optional[float]
    expected_returns: Optional[float]
    algorithm: str
    model_version: str
    confidence_lower: Optional[float] = None
    confidence_upper: Optional[float] = None
    samples_used: int = 0
    calculation_time_ms: float = 0.0
    metadata: Dict[str, Any] = None

    def __post_init__(self):
        if self.metadata is None:
            self.metadata = {}


class ForecastingAlgorithm(ABC):
    """
    Abstract base class for forecasting algorithms.

    All forecasting algorithms must implement this interface to be
    pluggable into the Demand Agent.

    Design principle:
        Each algorithm focuses on ONE forecasting method.
        Configuration and data loading are handled by the caller.
        Algorithms are stateless (pure functions over data).
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize algorithm with configuration.

        Args:
            config: Algorithm-specific configuration dictionary
        """
        self.config = config
        self.name = self.__class__.__name__
        self.model_version = "1.0"

    @abstractmethod
    def can_forecast(
        self,
        historical_samples: int,
        context: ForecastContext,
    ) -> Tuple[bool, Optional[str]]:
        """
        Determine if this algorithm can forecast given the available data.

        Args:
            historical_samples: Number of historical observations available
            context: Forecast context (station, hour, day, etc.)

        Returns:
            Tuple[bool, Optional[str]]: (can_forecast, reason_if_not)

        Example:
            >>> rolling_avg = RollingAverageForecaster(config)
            >>> can_forecast, reason = rolling_avg.can_forecast(5, context)
            >>> if not can_forecast:
            ...     print(f"Cannot forecast: {reason}")
        """
        pass

    @abstractmethod
    def forecast(
        self,
        historical_pickups: List[float],
        historical_returns: List[float],
        context: ForecastContext,
    ) -> ForecastResult:
        """
        Forecast expected pickups and returns.

        Args:
            historical_pickups: Previous pickup counts for same (station, dow, hour)
            historical_returns: Previous return counts for same (station, dow, hour)
            context: Forecast context information

        Returns:
            ForecastResult: Forecast with confidence estimates

        Note:
            - Input arrays are sorted chronologically (oldest first)
            - Current observation is EXCLUDED from input (never look ahead)
            - Return None for expected values if insufficient data
        """
        pass

    @abstractmethod
    def get_metadata(self) -> Dict[str, Any]:
        """
        Return algorithm-specific metadata and configuration.

        Used for logging, debugging, and model versioning.

        Returns:
            Dictionary with algorithm details
        """
        pass


class HistoricalMeanForecaster(ForecastingAlgorithm):
    """
    Simple historical average forecaster.

    Uses the mean of all previous observations for the same
    station, day of week, and hour.

    **Advantages:**
    - Simple, deterministic
    - Fast computation
    - Captures seasonal patterns (day+hour)
    - No future-data leakage

    **Disadvantages:**
    - All observations weighted equally
    - Cannot detect trends
    - Requires minimum samples
    - Treats outliers same as normal values

    **Example:**
        Previous observations: [4, 6, 8]
        Expected = (4 + 6 + 8) / 3 = 6.0
    """

    def can_forecast(
        self,
        historical_samples: int,
        context: ForecastContext,
    ) -> Tuple[bool, Optional[str]]:
        min_samples = self.config.get("min_samples", 3)
        if historical_samples < min_samples:
            return False, f"Need {min_samples} samples, have {historical_samples}"
        return True, None

    def forecast(
        self,
        historical_pickups: List[float],
        historical_returns: List[float],
        context: ForecastContext,
    ) -> ForecastResult:
        expected_pickups = None
        expected_returns = None
        samples_used = 0

        # Calculate average pickups
        if len(historical_pickups) >= self.config.get("min_samples", 3):
            expected_pickups = sum(historical_pickups) / len(historical_pickups)
            samples_used = len(historical_pickups)

        # Calculate average returns
        if len(historical_returns) >= self.config.get("min_samples", 3):
            expected_returns = sum(historical_returns) / len(historical_returns)
            samples_used = len(historical_returns)

        return ForecastResult(
            expected_pickups=expected_pickups,
            expected_returns=expected_returns,
            algorithm=self.name,
            model_version=self.model_version,
            samples_used=samples_used,
            metadata=self.get_metadata(),
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "historical_mean",
            "min_samples": self.config.get("min_samples", 3),
            "description": "Average of all previous observations",
        }


class RollingAverageForecaster(ForecastingAlgorithm):
    """
    Rolling average forecaster using recent observations.

    Uses the mean of the last N comparable days (e.g., last 7 days).
    More responsive to trend changes than historical mean.

    **Advantages:**
    - More responsive to recent changes
    - Captures short-term trends
    - Better for changing demand patterns

    **Disadvantages:**
    - Requires more recent data
    - May miss seasonal patterns if window too small
    - Ignores long-term stability

    **Configuration:**
        window_days: Number of past days to include (default: 7)

    **Example:**
        Last 7 Mondays at 9 AM: [4, 5, 7, 6, 8, 5, 6]
        Expected = sum / 7 = 5.86

    **When to use:**
    - 1-2 weeks of data available
    - Demand changing over time
    - Want responsiveness to recent patterns
    """

    def can_forecast(
        self,
        historical_samples: int,
        context: ForecastContext,
    ) -> Tuple[bool, Optional[str]]:
        min_samples = self.config.get("min_samples", 2)
        window_days = self.config.get("window_days", 7)

        if historical_samples < min_samples:
            return False, f"Need {min_samples} samples, have {historical_samples}"

        # Recommend at least 2 weeks to have meaningful rolling average
        if historical_samples < 2:
            return False, f"Need at least 2 observations for rolling average"

        return True, None

    def forecast(
        self,
        historical_pickups: List[float],
        historical_returns: List[float],
        context: ForecastContext,
    ) -> ForecastResult:
        window_days = self.config.get("window_days", 7)
        # Assume one observation per day for this station/dow/hour
        window_size = min(window_days, len(historical_pickups))

        expected_pickups = None
        expected_returns = None
        samples_used = 0

        if len(historical_pickups) >= 2:
            # Use most recent N observations
            recent_pickups = historical_pickups[-window_size:]
            expected_pickups = sum(recent_pickups) / len(recent_pickups)
            samples_used = len(recent_pickups)

        if len(historical_returns) >= 2:
            recent_returns = historical_returns[-window_size:]
            expected_returns = sum(recent_returns) / len(recent_returns)

        return ForecastResult(
            expected_pickups=expected_pickups,
            expected_returns=expected_returns,
            algorithm=self.name,
            model_version=self.model_version,
            samples_used=samples_used,
            metadata=self.get_metadata(),
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "rolling_average",
            "window_days": self.config.get("window_days", 7),
            "description": f"Average of last {self.config.get('window_days', 7)} days",
        }


class EWMAForecaster(ForecastingAlgorithm):
    """
    Exponentially Weighted Moving Average (EWMA) forecaster.

    Gives exponentially decaying weight to past observations.
    Recent observations have more influence than older ones.

    **Formula:**
        forecast_t = alpha * actual_{t-1} + (1 - alpha) * forecast_{t-1}

    **Advantages:**
    - Highly responsive to changes
    - Gives recent observations more weight
    - Smooth forecasts
    - Works with small data

    **Disadvantages:**
    - Requires careful alpha tuning
    - Lags behind sudden changes
    - Less effective with seasonal patterns

    **Configuration:**
        alpha: Smoothing factor (0.0-1.0)
               0.1 = less responsive, 0.3 = moderate, 0.5+ = very responsive

    **Example with alpha=0.2:**
        Previous forecast: 10.0
        Actual observation: 15.0
        New forecast = 0.2 * 15 + 0.8 * 10 = 3 + 8 = 11.0

    **When to use:**
    - Detecting demand shifts quickly
    - Responsive forecast needed
    - Smooth, continuous adjustments desired
    """

    def can_forecast(
        self,
        historical_samples: int,
        context: ForecastContext,
    ) -> Tuple[bool, Optional[str]]:
        # EWMA can work with just 1 or 2 samples
        if historical_samples < 1:
            return False, "EWMA needs at least 1 observation"
        return True, None

    def forecast(
        self,
        historical_pickups: List[float],
        historical_returns: List[float],
        context: ForecastContext,
    ) -> ForecastResult:
        alpha = self.config.get("alpha", 0.2)

        expected_pickups = None
        expected_returns = None
        samples_used = len(historical_pickups)

        if len(historical_pickups) >= 1:
            # Proper EWMA: start with first value, apply alpha iteratively
            ewma_pickups = historical_pickups[0]
            for i in range(1, len(historical_pickups)):
                ewma_pickups = alpha * historical_pickups[i] + (1 - alpha) * ewma_pickups
            expected_pickups = ewma_pickups

        if len(historical_returns) >= 1:
            ewma_returns = historical_returns[0]
            for i in range(1, len(historical_returns)):
                ewma_returns = alpha * historical_returns[i] + (1 - alpha) * ewma_returns
            expected_returns = ewma_returns

        return ForecastResult(
            expected_pickups=expected_pickups,
            expected_returns=expected_returns,
            algorithm=self.name,
            model_version=self.model_version,
            samples_used=samples_used,
            confidence_lower=expected_pickups * (1 - alpha) if expected_pickups else None,
            confidence_upper=expected_pickups * (1 + alpha) if expected_pickups else None,
            metadata=self.get_metadata(),
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "ewma",
            "alpha": self.config.get("alpha", 0.2),
            "description": f"Exponentially weighted average with alpha={self.config.get('alpha', 0.2)}",
        }


class SeasonalForecaster(ForecastingAlgorithm):
    """
    Seasonal decomposition forecaster.

    Separates trend, seasonality, and residual components.
    Uses additive or multiplicative decomposition.

    **Advantages:**
    - Captures seasonal patterns
    - Separates trend from seasonality
    - Better for long-term data
    - Handles weekly patterns (e.g., weekday vs weekend)

    **Disadvantages:**
    - Requires more data (3+ months recommended)
    - More complex computation
    - Slower than simpler methods
    - May not adapt quickly to sudden changes

    **Configuration:**
        period: Seasonal period (default: 7 for weekly)
        model: "additive" or "multiplicative"

    **When to use:**
    - 3+ months of historical data available
    - Clear seasonal patterns exist
    - Long-term forecasting needed
    - Willing to accept complexity for accuracy
    """

    def can_forecast(
        self,
        historical_samples: int,
        context: ForecastContext,
    ) -> Tuple[bool, Optional[str]]:
        min_samples = self.config.get("min_samples", 21)  # 3 weeks

        if historical_samples < min_samples:
            return False, f"Seasonal needs {min_samples} samples, have {historical_samples}"

        return True, None

    def forecast(
        self,
        historical_pickups: List[float],
        historical_returns: List[float],
        context: ForecastContext,
    ) -> ForecastResult:
        min_samples = self.config.get("min_samples", 21)
        period = self.config.get("period", 7)

        if len(historical_pickups) < min_samples:
            return ForecastResult(
                expected_pickups=None,
                expected_returns=None,
                algorithm=self.name,
                model_version=self.model_version,
                samples_used=0,
            )

        # Simple seasonal decomposition: trend + seasonal components
        # Trend = average of all values
        # Seasonal = deviation from trend for the same period position

        expected_pickups = self._seasonal_forecast(historical_pickups, period)
        expected_returns = self._seasonal_forecast(historical_returns, period)

        return ForecastResult(
            expected_pickups=expected_pickups,
            expected_returns=expected_returns,
            algorithm=self.name,
            model_version=self.model_version,
            samples_used=len(historical_pickups),
        )

    @staticmethod
    def _seasonal_forecast(
        historical_values: List[float], period: int
    ) -> Optional[float]:
        """
        Forecast using simple seasonal decomposition.

        Separates trend from seasonal component:
        - Trend: average of all values
        - Seasonal: average deviation for this period position
        """
        if not historical_values or len(historical_values) < period:
            return None

        overall_mean = sum(historical_values) / len(historical_values)

        # Collect values at the same period position
        seasonal_values = []
        for i in range(len(historical_values) % period, len(historical_values), period):
            seasonal_values.append(historical_values[i])

        if not seasonal_values:
            return overall_mean

        # Seasonal component = average of same-period values
        seasonal_mean = sum(seasonal_values) / len(seasonal_values)

        # Forecast = trend + seasonal adjustment
        return overall_mean + (seasonal_mean - overall_mean)

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "seasonal",
            "period": self.config.get("period", 7),
            "model": self.config.get("model", "additive"),
            "description": "Seasonal decomposition with trend and seasonality",
        }


def get_forecaster(
    algorithm_name: str,
    config: Dict[str, Any],
) -> ForecastingAlgorithm:
    """
    Factory function to get a forecaster instance.

    Args:
        algorithm_name: One of "historical_mean", "rolling_average", "ewma", "seasonal"
        config: Algorithm-specific configuration dictionary

    Returns:
        ForecastingAlgorithm instance

    Raises:
        ValueError: If algorithm name not recognized

    Example:
        >>> config = {"alpha": 0.2}
        >>> forecaster = get_forecaster("ewma", config)
        >>> result = forecaster.forecast(pickups, returns, context)
    """
    forecasters = {
        "historical_mean": HistoricalMeanForecaster,
        "rolling_average": RollingAverageForecaster,
        "ewma": EWMAForecaster,
        "seasonal": SeasonalForecaster,
    }

    if algorithm_name not in forecasters:
        raise ValueError(
            f"Unknown forecasting algorithm: {algorithm_name}. "
            f"Available: {', '.join(forecasters.keys())}"
        )

    return forecasters[algorithm_name](config)
