"""BikeFlow Anomaly Detection Agent.

Detects unusually high or low pickup/return counts by comparing actual
station-hour activity with the historical-only demand baseline produced by
DemandAnalysisAgent.

The agent writes one anomaly row per qualifying metric/dimension. Each run is
linked to its own agent_runs record, so repeated executions remain auditable.
"""

from typing import Any


class AnomalyDetectionAgent:
    def __init__(
        self,
        time_zone: str = "America/New_York",
        baseline_method: str = "weekday_hour_historical_mean_min3",
        min_absolute_difference: float = 3.0,
        min_relative_deviation: float = 0.25,
        medium_threshold: float = 0.40,
        high_threshold: float = 0.60,
        critical_threshold: float = 0.80,
    ):
        """Create an anomaly detector with configurable practical thresholds.

        relative_deviation = abs(actual - expected) /
                             max(abs(actual), abs(expected), 1)

        The score is symmetric and ranges from 0 to 1. For example, an actual
        value of 20 against an expected value of 10 scores 0.5; an actual value
        of 0 against an expected value of 10 scores 1.0.
        """
        if min_absolute_difference < 0:
            raise ValueError("min_absolute_difference cannot be negative")
        if not 0 <= min_relative_deviation <= 1:
            raise ValueError("min_relative_deviation must be between 0 and 1")
        if not (
            0 <= medium_threshold <= high_threshold <= critical_threshold <= 1
        ):
            raise ValueError(
                "Severity thresholds must satisfy 0 <= medium <= high "
                "<= critical <= 1"
            )

        self.time_zone = time_zone
        self.baseline_method = baseline_method
        self.min_absolute_difference = float(min_absolute_difference)
        self.min_relative_deviation = float(min_relative_deviation)
        self.medium_threshold = float(medium_threshold)
        self.high_threshold = float(high_threshold)
        self.critical_threshold = float(critical_threshold)

    def run(self, conn, agent_run_id) -> dict[str, Any]:
        """Detect anomalies and insert them using the caller's transaction.

        This method deliberately does not commit. The worker owns transaction
        management and updates the corresponding agent_runs row.
        """
        if agent_run_id is None:
            raise ValueError("agent_run_id is required")

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    COUNT(*),
                    MIN(bucket_start),
                    MAX(bucket_start),
                    COUNT(*) FILTER (
                        WHERE forecast_method = %s
                          AND expected_pickups IS NOT NULL
                          AND expected_returns IS NOT NULL
                    )
                FROM station_hourly_metrics
                """,
                (self.baseline_method,),
            )
            (
                total_metrics,
                window_start,
                window_end,
                eligible_metrics,
            ) = cur.fetchone()

            if total_metrics == 0:
                raise ValueError("station_hourly_metrics contains no records")

            if eligible_metrics == 0:
                raise ValueError(
                    "No metrics have the required demand baseline "
                    f"'{self.baseline_method}'. Run the Demand Agent first."
                )

            # Evaluate pickups and returns independently. The score uses the
            # larger of actual, expected, or 1 as denominator so that the score
            # is symmetric and safe when the expected count is zero.
            cur.execute(
                """
                WITH metric_values AS (
                    SELECT
                        metric_id,
                        station_id,
                        bucket_start,
                        forecast_method,
                        'pickups'::TEXT AS dimension,
                        pickup_count::DOUBLE PRECISION AS observed_value,
                        expected_pickups::DOUBLE PRECISION AS expected_value
                    FROM station_hourly_metrics
                    WHERE forecast_method = %s
                      AND expected_pickups IS NOT NULL

                    UNION ALL

                    SELECT
                        metric_id,
                        station_id,
                        bucket_start,
                        forecast_method,
                        'returns'::TEXT AS dimension,
                        return_count::DOUBLE PRECISION AS observed_value,
                        expected_returns::DOUBLE PRECISION AS expected_value
                    FROM station_hourly_metrics
                    WHERE forecast_method = %s
                      AND expected_returns IS NOT NULL
                ),
                scored AS (
                    SELECT
                        *,
                        ABS(observed_value - expected_value)
                            AS absolute_difference,
                        ABS(observed_value - expected_value)
                            / GREATEST(
                                ABS(observed_value),
                                ABS(expected_value),
                                1.0
                            ) AS anomaly_score
                    FROM metric_values
                ),
                qualified AS (
                    SELECT
                        *,
                        CASE
                            WHEN dimension = 'pickups'
                                 AND observed_value > expected_value
                                THEN 'pickup_spike'
                            WHEN dimension = 'pickups'
                                 AND observed_value < expected_value
                                THEN 'pickup_drop'
                            WHEN dimension = 'returns'
                                 AND observed_value > expected_value
                                THEN 'return_spike'
                            WHEN dimension = 'returns'
                                 AND observed_value < expected_value
                                THEN 'return_drop'
                        END AS anomaly_type,
                        CASE
                            WHEN anomaly_score >= %s THEN 'critical'
                            WHEN anomaly_score >= %s THEN 'high'
                            WHEN anomaly_score >= %s THEN 'medium'
                            ELSE 'low'
                        END AS severity
                    FROM scored
                    WHERE observed_value <> expected_value
                      AND absolute_difference >= %s
                      AND anomaly_score >= %s
                ),
                inserted AS (
                    INSERT INTO station_anomalies (
                        station_id,
                        metric_id,
                        detected_at,
                        anomaly_type,
                        observed_value,
                        expected_value,
                        anomaly_score,
                        severity,
                        description,
                        evidence,
                        agent_run_id
                    )
                    SELECT
                        station_id,
                        metric_id,
                        CURRENT_TIMESTAMP,
                        anomaly_type,
                        observed_value,
                        expected_value,
                        anomaly_score,
                        severity,
                        dimension || ' at station ' || station_id ||
                        ': observed ' ||
                        ROUND(observed_value::NUMERIC, 2)::TEXT ||
                        ', expected ' ||
                        ROUND(expected_value::NUMERIC, 2)::TEXT ||
                        ' (normalized deviation ' ||
                        ROUND((anomaly_score * 100.0)::NUMERIC, 2)::TEXT ||
                        '%%)',
                        jsonb_build_object(
                            'dimension', dimension,
                            'bucket_start_utc', bucket_start,
                            'bucket_start_local',
                                bucket_start AT TIME ZONE %s,
                            'observed_value', observed_value,
                            'expected_value', expected_value,
                            'absolute_difference', absolute_difference,
                            'relative_deviation', anomaly_score,
                            'time_zone', %s,
                            'forecast_method', forecast_method,
                            'minimum_absolute_difference', %s,
                            'minimum_relative_deviation', %s
                        ),
                        %s
                    FROM qualified
                    RETURNING severity, anomaly_type
                )
                SELECT
                    COUNT(*) AS anomalies_detected,
                    COUNT(*) FILTER (WHERE severity = 'low') AS low_count,
                    COUNT(*) FILTER (WHERE severity = 'medium') AS medium_count,
                    COUNT(*) FILTER (WHERE severity = 'high') AS high_count,
                    COUNT(*) FILTER (WHERE severity = 'critical') AS critical_count,
                    COUNT(*) FILTER (WHERE anomaly_type = 'pickup_spike')
                        AS pickup_spikes,
                    COUNT(*) FILTER (WHERE anomaly_type = 'pickup_drop')
                        AS pickup_drops,
                    COUNT(*) FILTER (WHERE anomaly_type = 'return_spike')
                        AS return_spikes,
                    COUNT(*) FILTER (WHERE anomaly_type = 'return_drop')
                        AS return_drops
                FROM inserted
                """,
                (
                    self.baseline_method,
                    self.baseline_method,
                    self.critical_threshold,
                    self.high_threshold,
                    self.medium_threshold,
                    self.min_absolute_difference,
                    self.min_relative_deviation,
                    self.time_zone,
                    self.time_zone,
                    self.min_absolute_difference,
                    self.min_relative_deviation,
                    agent_run_id,
                ),
            )

            (
                anomalies_detected,
                low_count,
                medium_count,
                high_count,
                critical_count,
                pickup_spikes,
                pickup_drops,
                return_spikes,
                return_drops,
            ) = cur.fetchone()

        return {
            "agent_name": "anomaly",
            "total_metrics": total_metrics,
            "eligible_metrics": eligible_metrics,
            "anomalies_detected": anomalies_detected,
            "severity_counts": {
                "low": low_count,
                "medium": medium_count,
                "high": high_count,
                "critical": critical_count,
            },
            "anomaly_type_counts": {
                "pickup_spike": pickup_spikes,
                "pickup_drop": pickup_drops,
                "return_spike": return_spikes,
                "return_drop": return_drops,
            },
            "input_window_start": window_start,
            "input_window_end": window_end,
            "time_zone": self.time_zone,
            "baseline_method": self.baseline_method,
            "min_absolute_difference": self.min_absolute_difference,
            "min_relative_deviation": self.min_relative_deviation,
            "severity_thresholds": {
                "medium": self.medium_threshold,
                "high": self.high_threshold,
                "critical": self.critical_threshold,
            },
        }
