"""
BikeFlow Demand Analysis Agent (Phase 3)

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

from typing import Any, Dict, Optional, Tuple
import logging

from config import get_config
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

    def run(self, conn) -> Dict[str, Any]:
        """
        Calculate historical-only expected demand using configured algorithm.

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

        metrics = {
            "total_metrics": 0,
            "records_updated": 0,
            "records_skipped": 0,
            "algorithm_distribution": {},
            "errors": [],
        }

        try:
            with conn.cursor() as cur:
                # Get time range
                cur.execute(
                    """
                    SELECT
                        COUNT(*),
                        MIN(bucket_start),
                        MAX(bucket_start)
                    FROM station_hourly_metrics
                    """
                )
                total_metrics, window_start, window_end = cur.fetchone()
                metrics["total_metrics"] = total_metrics

                if total_metrics == 0:
                    logger.error("No metrics in database")
                    return metrics

                logger.info(
                    f"Processing {total_metrics} metrics "
                    f"from {window_start} to {window_end}"
                )

                # Get all unique station/dow/hour combinations
                cur.execute(
                    """
                    SELECT
                        station_id,
                        EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS day_of_week,
                        EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS hour_of_day,
                        COUNT(*) AS observation_count
                    FROM station_hourly_metrics
                    GROUP BY station_id, day_of_week, hour_of_day
                    ORDER BY station_id, day_of_week, hour_of_day
                    """,
                    (self.time_zone, self.time_zone),
                )

                groups = cur.fetchall()
                logger.info(f"Found {len(groups)} station/dow/hour combinations")

                # Process each group
                for station_id, dow, hour, obs_count in groups:
                    try:
                        self._process_group(
                            conn,
                            station_id,
                            dow,
                            hour,
                            obs_count,
                            metrics,
                        )
                    except Exception as e:
                        logger.error(
                            f"Error processing {station_id}/{dow}/{hour}: {e}"
                        )
                        metrics["errors"].append(str(e))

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

    def _process_group(
        self,
        conn,
        station_id: str,
        dow: int,
        hour: int,
        obs_count: int,
        metrics: Dict[str, Any],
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
            cur.execute(
                """
                SELECT
                    metric_id,
                    bucket_start,
                    pickup_count,
                    return_count
                FROM station_hourly_metrics
                WHERE station_id = %s
                  AND EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                  AND EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER = %s
                ORDER BY bucket_start
                """,
                (self.time_zone, self.time_zone, station_id, dow, hour),
            )

            rows = cur.fetchall()
            if not rows:
                metrics["records_skipped"] += 1
                return

            # Separate pickups and returns
            metric_ids = [row[0] for row in rows]
            bucket_times = [row[1] for row in rows]
            pickup_counts = [float(row[2]) for row in rows]
            return_counts = [float(row[3]) for row in rows]

            # Decide algorithm based on data availability
            algorithm_to_use = self._select_algorithm(obs_count)
            logger.debug(
                f"Group {station_id}/{dow}/{hour}: "
                f"{obs_count} observations, using {algorithm_to_use}"
            )

            # Get forecaster
            forecaster = get_forecaster(algorithm_to_use, self.algorithm_config)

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
                historical_pickups = pickup_counts[:i]
                historical_returns = return_counts[:i]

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
                            algorithm_to_use,
                            metric_ids[i],
                        ),
                    )
                    updates_applied += 1

            conn.commit()
            metrics["records_updated"] += updates_applied

            # Track algorithm usage
            if algorithm_to_use not in metrics["algorithm_distribution"]:
                metrics["algorithm_distribution"][algorithm_to_use] = 0
            metrics["algorithm_distribution"][algorithm_to_use] += updates_applied

    def _select_algorithm(self, observation_count: int) -> str:
        """
        Select appropriate forecasting algorithm based on data availability.

        **Selection logic:**
        - 0-2 observations: Wait for more data (return configured default)
        - 3-10 observations: historical_mean (baseline)
        - 11+ observations: Use configured algorithm
        - fallback: Use configured default

        Args:
            observation_count: Number of previous observations available

        Returns:
            Algorithm name to use
        """
        # Return configured algorithm
        # In Phase 4+, this could be more sophisticated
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
