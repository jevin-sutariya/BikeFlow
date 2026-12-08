"""
BikeFlow Demand Analysis Agent Module

Provides demand forecasting with pluggable algorithms.

Algorithms:
- historical_mean: Simple average (default)
- rolling_average: Recent trend following
- ewma: Exponentially weighted moving average
- seasonal: Seasonal decomposition

Backtesting:
- Evaluate algorithms against historical data
- Proper time-series cross-validation
- Accuracy metrics (MAE, RMSE, WAPE, sMAPE)

Usage:
    from agents.demand import get_forecaster, get_backtester

    # Forecast
    forecaster = get_forecaster("rolling_average", config)
    result = forecaster.forecast(pickups, returns, context)

    # Backtest
    backtester = get_backtester(conn)
    results = backtester.evaluate_algorithm("ewma", config)
"""

from agents.demand.strategies import (
    ForecastingAlgorithm,
    ForecastContext,
    ForecastResult,
    get_forecaster,
    HistoricalMeanForecaster,
    RollingAverageForecaster,
    EWMAForecaster,
    SeasonalForecaster,
)

from agents.demand.backtester import (
    ForecastingBacktester,
    BacktestResult,
)


def get_backtester(conn):
    """Get a backtester instance."""
    return ForecastingBacktester(conn)


__all__ = [
    "ForecastingAlgorithm",
    "ForecastContext",
    "ForecastResult",
    "get_forecaster",
    "get_backtester",
    "HistoricalMeanForecaster",
    "RollingAverageForecaster",
    "EWMAForecaster",
    "SeasonalForecaster",
    "ForecastingBacktester",
    "BacktestResult",
]
