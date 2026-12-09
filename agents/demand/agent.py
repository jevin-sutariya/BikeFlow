
"""
BikeFlow Demand Analysis Agent.

Calculates expected pickups and returns for each station
using only previous observations from the same weekday
and local hour.

Future observations are never included in a baseline.
"""

from typing import Any


class DemandAnalysisAgent:
    def __init__(
        self,
        min_baseline_samples: int = 3,
        time_zone: str = "America/New_York",
    ):
        if min_baseline_samples < 2:
            raise ValueError("min_baseline_samples must be at least 2")

        self.min_baseline_samples = min_baseline_samples
        self.time_zone = time_zone

        self.forecast_method = (
            f"weekday_hour_historical_mean_min"
            f"{min_baseline_samples}"
        )

    def run(self, conn) -> dict[str, Any]:
        """
        Calculate historical-only expected demand.

        The method does not commit. Transaction management belongs
        to the worker that records the agent execution.
        """

        with conn.cursor() as cur:

            # Get dataset time range and observation count.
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

            if total_metrics == 0:
                raise ValueError(
                    "station_hourly_metrics contains no records."
                )

            # Build historical-only baselines.
            cur.execute(
                """
                WITH metric_context AS (
                    SELECT
                        metric_id,
                        station_id,
                        bucket_start,
                        pickup_count,
                        return_count,

                        EXTRACT(
                            DOW FROM (
                                bucket_start AT TIME ZONE %s
                            )
                        )::INTEGER AS local_day_of_week,

                        EXTRACT(
                            HOUR FROM (
                                bucket_start AT TIME ZONE %s
                            )
                        )::INTEGER AS local_hour

                    FROM station_hourly_metrics
                ),

                baselines AS (
                    SELECT
                        metric_id,

                        COUNT(*) OVER baseline_window
                            AS baseline_samples,

                        AVG(
                            pickup_count::DOUBLE PRECISION
                        ) OVER baseline_window
                            AS expected_pickups,

                        AVG(
                            return_count::DOUBLE PRECISION
                        ) OVER baseline_window
                            AS expected_returns

                    FROM metric_context

                    WINDOW baseline_window AS (
                        PARTITION BY
                            station_id,
                            local_day_of_week,
                            local_hour

                        ORDER BY
                            bucket_start,
                            metric_id

                        ROWS BETWEEN UNBOUNDED PRECEDING
                            AND 1 PRECEDING
                    )
                )

                UPDATE station_hourly_metrics AS metrics

                SET
                    expected_pickups = CASE
                        WHEN baselines.baseline_samples >= %s
                        THEN baselines.expected_pickups
                        ELSE NULL
                    END,

                    expected_returns = CASE
                        WHEN baselines.baseline_samples >= %s
                        THEN baselines.expected_returns
                        ELSE NULL
                    END,

                    forecast_method = CASE
                        WHEN baselines.baseline_samples >= %s
                        THEN %s
                        ELSE NULL
                    END

                FROM baselines

                WHERE metrics.metric_id = baselines.metric_id
                """,
                (
                    self.time_zone,
                    self.time_zone,
                    self.min_baseline_samples,
                    self.min_baseline_samples,
                    self.min_baseline_samples,
                    self.forecast_method,
                ),
            )

            rows_updated = cur.rowcount

            # Count records with and without a usable baseline.
            cur.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE forecast_method = %s
                    ),

                    COUNT(*) FILTER (
                        WHERE forecast_method IS NULL
                    )

                FROM station_hourly_metrics
                """,
                (self.forecast_method,),
            )

            metrics_with_baseline, metrics_without_baseline = (
                cur.fetchone()
            )

        return {
            "agent_name": "demand",
            "total_metrics": total_metrics,
            "records_processed": metrics_with_baseline,
            "records_without_baseline": metrics_without_baseline,
            "rows_updated": rows_updated,
            "input_window_start": window_start,
            "input_window_end": window_end,
            "minimum_baseline_samples": self.min_baseline_samples,
            "time_zone": self.time_zone,
            "forecast_method": self.forecast_method,
        }
