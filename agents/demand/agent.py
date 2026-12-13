"""
BikeFlow Demand Analysis Agent.

Enhanced version supporting multiple forecasting algorithms with
configuration-driven selection.

The agent reads configuration, selects the best algorithm based on data
availability, and calculates expected demand.

Algorithms supported:
- historical_mean: Default, works with 3+ observations
- rolling_average: Responsive, needs 1-2 weeks data
- ewma: Smooth trending, works with minimal data
- seasonal: Seasonal patterns, needs 3+ months

Usage:
    from agents.demand.agent import DemandAnalysisAgent
    from config import get_config
    import database

    config = get_config()
    agent = DemandAnalysisAgent(config.demand)

    conn = database.get_db_connection()
    result = agent.run(conn)
"""

from bisect import bisect_left
from collections import defaultdict
from typing import Any, Dict, Optional, Tuple
import logging
from datetime import date, datetime, time, timedelta, timezone

from psycopg2.extras import execute_values

from utils import get_logger
from agents.demand.strategies import get_forecaster, ForecastContext

logger = get_logger(__name__)


class DemandAnalysisAgent:
    """
    Demand Analysis Agent - Multiple algorithm forecaster.

    Responsibilities:
    1. Load configuration for forecasting algorithm selection
    2. Determine which algorithm is appropriate per station/hour
    3. Calculate expected pickups and returns
    4. Update database with baselines
    5. Record execution metrics

    **Algorithm Selection Strategy:**
    - Very little data (0-2): Hold for more data
    - 3-10 observations: historical_mean
    - 1-2 weeks: rolling_average
    - 1+ months: ewma or seasonal depending on patterns
    - 3+ months: seasonal (if available)
    - 6+ months: Consider machine learning (Phase 4+)

    **Configuration-driven:**
    - Which algorithm to use (default: historical_mean)
    - Algorithm-specific parameters (alpha, window, etc.)
    - Minimum samples required
    - Timezone handling
    """

    def __init__(self, demand_config: Dict[str, Any]):
        """
        Initialize Demand Agent with configuration.

        Args:
            demand_config: Configuration object (from config.demand)
                          or dictionary with algorithm settings
        """
        self.config = demand_config
        self.algorithm_name = demand_config.get(
            "forecasting_algorithm", "historical_mean"
        )
        self.time_zone = demand_config.get("time_zone", "America/New_York")
        self.min_baseline_samples = demand_config.get("min_baseline_samples", 3)

        # Build algorithm-specific config
        self.algorithm_config = {
            "min_samples": self.min_baseline_samples,
            "alpha": demand_config.get("ewma_alpha", 0.2),
            "window_days": demand_config.get("rolling_window_days", 7),
            "period": 7,  # Weekly seasonality
        }

        logger.info(
            f"Demand Agent initialized with algorithm: {self.algorithm_name}, "
            f"timezone: {self.time_zone}"
        )

    def run(
        self, conn, *, target_date: date | None = None, history_observations: int = 3
    ) -> Dict[str, Any]:
        """
        Calculate historical expected demand using only data through target_date.

        **Execution Steps:**
        1. Load all metrics and determine grouping (station, dow, hour)
        2. For each group, get historical observations
        3. Select algorithm based on data availability
        4. Run forecast
        5. Update database with results
        6. Return execution summary

        Args:
            conn: PostgreSQL database connection

        Returns:
            Dictionary with execution metrics:
            - total_metrics: Total station-hour records processed
            - records_updated: Successfully calculated baselines
            - algorithm_distribution: Count by algorithm used
            - algorithms_attempted: Which algorithms were tried
            - errors: Any errors encountered
        """
        logger.info("Demand Agent starting")
        if history_observations < 1:
            raise ValueError("history_observations must be at least 1")
        cutoff = None
        if target_date is not None:
            cutoff = datetime.combine(
                target_date + timedelta(days=1), time.min, tzinfo=timezone.utc
            )

        metrics = {
            "total_metrics": 0,
            "records_updated": 0,
            "records_skipped": 0,
            "algorithm_distribution": {},
            "baseline_fallback_counts": {
                "limited_comparable_history": 0,
                "same_station_hour_history": 0,
                "no_prior_history": 0,
            },
            "errors": [],
        }

        try:
            if target_date is not None:
                return self._run_target_date(
                    conn,
                    target_date,
                    history_observations=history_observations,
                    metrics=metrics,
                )

            with conn.cursor() as cur:
                # Get time range
                query = """
                    SELECT
                        COUNT(*),
                        MIN(bucket_start),
                        MAX(bucket_start)
                    FROM station_hourly_metrics
                """
                params = ()
                if cutoff is not None:
                    query += " WHERE bucket_start < %s"
                    params = (cutoff,)
                cur.execute(query, params)
                total_metrics, window_start, window_end = cur.fetchone()
                metrics["total_metrics"] = total_metrics
                metrics["input_window_start"] = window_start
                metrics["input_window_end"] = window_end

                if total_metrics == 0:
                    logger.error("No metrics in database")
                    return metrics

                logger.info(
                    f"Processing {total_metrics} metrics "
                    f"from {window_start} to {window_end}"
                )

                # Get all unique station/dow/hour combinations
                query = """
                    SELECT
                        station_id,
                        EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS day_of_week,
                        EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS hour_of_day,
                        COUNT(*) AS observation_count
                    FROM station_hourly_metrics
                    {cutoff_clause}
                    GROUP BY station_id, day_of_week, hour_of_day
                    ORDER BY station_id, day_of_week, hour_of_day
                """
                cutoff_clause = "WHERE bucket_start < %s" if cutoff is not None else ""
                params = (self.time_zone, self.time_zone)
                if cutoff is not None:
                    params += (cutoff,)
                cur.execute(query.format(cutoff_clause=cutoff_clause), params)

                groups = cur.fetchall()
                logger.info(f"Found {len(groups)} station/dow/hour combinations")

                # Process each group
                for station_id, dow, hour, obs_count in groups:
                    self._process_group(
                        conn,
                        station_id,
                        dow,
                        hour,
                        obs_count,
                        metrics,
                        cutoff=cutoff,
                        history_observations=history_observations,
                    )

            logger.info(
                f"Demand Agent complete: "
                f"{metrics['records_updated']} baseline updates, "
                f"{metrics['records_skipped']} skipped"
            )

            return metrics

        except Exception as e:
            logger.error(f"Demand Agent failed: {e}")
            metrics["errors"].append(str(e))
            raise

    def _run_target_date(
        self,
        conn,
        target_date: date,
        *,
        history_observations: int,
        metrics: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Calculate baselines for this date using only its prior observations."""
        start_at = datetime.combine(target_date, time.min, tzinfo=timezone.utc)
        end_at = start_at + timedelta(days=1)

        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE station_hourly_metrics
                SET expected_pickups = NULL,
                    expected_returns = NULL,
                    forecast_method = NULL,
                    baseline_confidence = 'none'
                WHERE bucket_start >= %s AND bucket_start < %s
                """,
                (start_at, end_at),
            )
            cur.execute(
                """
                SELECT
                    metric_id,
                    station_id,
                    bucket_start,
                    pickup_count,
                    return_count,
                    EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER,
                    EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                FROM station_hourly_metrics
                WHERE bucket_start >= %s AND bucket_start < %s
                ORDER BY station_id, bucket_start
                """,
                (self.time_zone, self.time_zone, start_at, end_at),
            )
            target_rows = cur.fetchall()

            metrics["total_metrics"] = len(target_rows)
            if not target_rows:
                logger.warning("No demand metrics found for %s", target_date)
                return metrics

            metrics["input_window_start"] = min(row[2] for row in target_rows)
            metrics["input_window_end"] = max(row[2] for row in target_rows)
            station_ids = sorted({row[1] for row in target_rows})
            cur.execute(
                """
                SELECT
                    station_id,
                    bucket_start,
                    pickup_count,
                    return_count,
                    EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER,
                    EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                FROM station_hourly_metrics
                WHERE station_id = ANY(%s) AND bucket_start < %s
                ORDER BY station_id, bucket_start
                """,
                (self.time_zone, self.time_zone, station_ids, end_at),
            )
            history_rows = cur.fetchall()

            comparable_history = defaultdict(list)
            station_hour_history = defaultdict(list)
            for station_id, bucket_start, pickups, returns, dow, hour in history_rows:
                history = (bucket_start, float(pickups), float(returns))
                comparable_history[(station_id, dow, hour)].append(history)
                station_hour_history[(station_id, hour)].append(history)

            updates = []
            fallback_config = {**self.algorithm_config, "min_samples": 1}
            fallback_forecaster = get_forecaster(
                "historical_mean", fallback_config
            )
            for (
                metric_id,
                station_id,
                bucket_start,
                pickups,
                returns,
                dow,
                hour,
            ) in target_rows:
                exact_rows = comparable_history[(station_id, dow, hour)]
                exact_times = [row[0] for row in exact_rows]
                exact_index = bisect_left(exact_times, bucket_start)
                prior_rows = exact_rows[
                    max(0, exact_index - history_observations):exact_index
                ]

                if prior_rows:
                    fallback_type = (
                        "limited_comparable_history"
                        if len(prior_rows) < self.min_baseline_samples
                        else None
                    )
                else:
                    alternate_rows = station_hour_history[(station_id, hour)]
                    alternate_times = [row[0] for row in alternate_rows]
                    alternate_index = bisect_left(alternate_times, bucket_start)
                    prior_rows = alternate_rows[
                        max(0, alternate_index - history_observations):alternate_index
                    ]
                    fallback_type = (
                        "same_station_hour_history"
                        if prior_rows
                        else "no_prior_history"
                    )

                if not prior_rows:
                    metrics["records_skipped"] += 1
                    metrics["baseline_fallback_counts"][fallback_type] += 1
                    continue

                historical_pickups = [row[1] for row in prior_rows]
                historical_returns = [row[2] for row in prior_rows]
                context = ForecastContext(
                    station_id=station_id,
                    bucket_start=bucket_start,
                    day_of_week=dow,
                    hour_of_day=hour,
                    timezone=self.time_zone,
                )
                algorithm_to_use = self._select_algorithm(len(prior_rows))
                forecaster = get_forecaster(
                    algorithm_to_use, self.algorithm_config
                )
                can_forecast, _reason = forecaster.can_forecast(
                    len(prior_rows), context
                )
                used_fallback_forecaster = not can_forecast
                if used_fallback_forecaster:
                    forecaster = fallback_forecaster

                forecast = forecaster.forecast(
                    historical_pickups,
                    historical_returns,
                    context,
                )
                if (
                    forecast.expected_pickups is None
                    or forecast.expected_returns is None
                ):
                    metrics["records_skipped"] += 1
                    metrics["baseline_fallback_counts"]["no_prior_history"] += 1
                    continue

                confidence = (
                    "standard"
                    if fallback_type is None
                    and not used_fallback_forecaster
                    and len(prior_rows) >= self.min_baseline_samples
                    else "low"
                )
                if fallback_type is not None:
                    metrics["baseline_fallback_counts"][fallback_type] += 1
                algorithm_label = (
                    "historical_mean_fallback"
                    if used_fallback_forecaster
                    else algorithm_to_use
                )
                distribution = metrics["algorithm_distribution"]
                distribution[algorithm_label] = (
                    distribution.get(algorithm_label, 0) + 1
                )
                updates.append(
                    (
                        forecast.expected_pickups,
                        forecast.expected_returns,
                        self.algorithm_name,
                        confidence,
                        metric_id,
                    )
                )

            if updates:
                execute_values(
                    cur,
                    """
                    UPDATE station_hourly_metrics AS metric
                    SET expected_pickups = update_values.expected_pickups,
                        expected_returns = update_values.expected_returns,
                        forecast_method = update_values.forecast_method,
                        baseline_confidence = update_values.baseline_confidence
                    FROM (VALUES %s) AS update_values(
                        expected_pickups, expected_returns, forecast_method,
                        baseline_confidence, metric_id
                    )
                    WHERE metric.metric_id = update_values.metric_id
                    """,
                    updates,
                    page_size=1000,
                )
                metrics["records_updated"] = len(updates)
                metrics["records_processed"] = len(updates)

        logger.info(
            "Demand Agent complete for %s: %s baseline updates, %s skipped",
            target_date,
            metrics["records_updated"],
            metrics["records_skipped"],
        )
        return metrics

    def _process_group(
        self,
        conn,
        station_id: str,
        dow: int,
        hour: int,
        obs_count: int,
        metrics: Dict[str, Any],
        *,
        cutoff: datetime | None = None,
        history_observations: int = 3,
    ) -> None:
        """
        Process a single station/dow/hour group.

        Steps:
        1. Load historical observations for this group
        2. Determine which algorithm to use
        3. Run forecast
        4. Update database with result
        """
        with conn.cursor() as cur:
            # Load historical data
            query = """
                SELECT
                    metric_id,
                    bucket_start,
                    pickup_count,
                    return_count
                FROM station_hourly_metrics
                WHERE station_id = %s
                  AND EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                  AND EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                  {cutoff_clause}
                ORDER BY bucket_start
            """
            cutoff_clause = "AND bucket_start < %s" if cutoff is not None else ""
            params = (station_id, self.time_zone, dow, self.time_zone, hour)
            if cutoff is not None:
                params += (cutoff,)
            cur.execute(query.format(cutoff_clause=cutoff_clause), params)

            rows = cur.fetchall()
            if not rows:
                metrics["records_skipped"] += 1
                return

            # Separate pickups and returns
            metric_ids = [row[0] for row in rows]
            bucket_times = [row[1] for row in rows]
            pickup_counts = [float(row[2]) for row in rows]
            return_counts = [float(row[3]) for row in rows]

            forecasters = {}

            # Create forecast context using FIRST observation time
            context = ForecastContext(
                station_id=station_id,
                bucket_start=bucket_times[0],
                day_of_week=dow,
                hour_of_day=hour,
                timezone=self.time_zone,
            )

            # For each observation, calculate baseline using only PRIOR data
            updates_applied = 0
            for i in range(len(metric_ids)):
                # Historical data is ONLY observations before this one
                history_start = max(0, i - history_observations) if cutoff else 0
                historical_pickups = pickup_counts[history_start:i]
                historical_returns = return_counts[history_start:i]
                algorithm_to_use = self._select_algorithm(
                    min(i, history_observations)
                    if self.algorithm_name == "auto" and cutoff
                    else i if self.algorithm_name == "auto"
                    else obs_count
                )
                if algorithm_to_use not in forecasters:
                    forecasters[algorithm_to_use] = get_forecaster(
                        algorithm_to_use, self.algorithm_config
                    )
                forecaster = forecasters[algorithm_to_use]

                # Can algorithm forecast?
                can_forecast, reason = forecaster.can_forecast(
                    len(historical_pickups), context
                )
                if not can_forecast:
                    continue

                # Run forecast
                forecast_result = forecaster.forecast(
                    historical_pickups,
                    historical_returns,
                    context,
                )

                # Update database
                if (forecast_result.expected_pickups is not None or
                    forecast_result.expected_returns is not None):

                    cur.execute(
                        """
                        UPDATE station_hourly_metrics
                        SET
                            expected_pickups = %s,
                            expected_returns = %s,
                            forecast_method = %s
                        WHERE metric_id = %s
                        """,
                        (
                            forecast_result.expected_pickups,
                            forecast_result.expected_returns,
                            "auto" if self.algorithm_name == "auto" else algorithm_to_use,
                            metric_ids[i],
                        ),
                    )
                    updates_applied += 1
                    distribution = metrics["algorithm_distribution"]
                    distribution[algorithm_to_use] = distribution.get(algorithm_to_use, 0) + 1

            metrics["records_updated"] += updates_applied
            metrics["records_processed"] = metrics["records_updated"]

    def _select_algorithm(self, observation_count: int) -> str:
        """Select from prior comparable observations, never future group size."""
        if self.algorithm_name == "auto":
            window = self.algorithm_config["window_days"]
            if observation_count >= max(self.min_baseline_samples, 3 * window):
                return "ewma"
            if observation_count >= max(self.min_baseline_samples, window):
                return "rolling_average"
            return "historical_mean"
        return self.algorithm_name

    def to_summary(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """
        Convert raw result to summary for logging and storage.

        Args:
            result: Raw execution result

        Returns:
            Structured summary dictionary
        """
        return {
            "agent_name": "demand",
            "total_metrics": result.get("total_metrics", 0),
            "records_processed": result.get("records_updated", 0),
            "records_skipped": result.get("records_skipped", 0),
            "algorithm_used": self.algorithm_name,
            "algorithm_distribution": result.get("algorithm_distribution", {}),
            "errors": result.get("errors", []),
        }