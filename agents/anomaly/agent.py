"""
BikeFlow Anomaly Detection Agent

Enhanced version with:
- Multiple detection strategies (relative_deviation, z_score, mad)
- Configuration-driven algorithm selection
- Anomaly lifecycle management (NEW, ACTIVE, ESCALATED, RESOLVED, EXPIRED)
- Automatic deduplication
- Dynamic severity calculation

Usage:
    from agents.anomaly.agent import AnomalyDetectionAgent
    from config import get_config
    import database

    config = get_config()
    agent = AnomalyDetectionAgent(config.anomaly)

    conn = database.get_db_connection()
    result = agent.run(conn, demand_agent_run_id)
"""

from typing import Any, Dict, Optional, List
from datetime import datetime
from psycopg2.extras import Json

from utils import get_logger
from agents.anomaly.strategies import get_detector
from agents.anomaly.lifecycle import AnomalyLifecycleManager

logger = get_logger(__name__)


class AnomalyDetectionAgent:
    """
    Anomaly Detection Agent with lifecycle management.

    Responsibilities:
    1. Load configuration for detection algorithm
    2. For each metric with valid baseline, run detection
    3. Determine anomaly type (spike/drop)
    4. Calculate severity
    5. Update or create anomaly lifecycle
    6. Record execution metrics

    **Deduplication:**
    - Anomalies are deduplicated by (metric, type)
    - Persistent anomalies tracked via lifecycle (NEW → ACTIVE → ESCALATED)
    - Automatic expiration after configured period

    **Severity Calculation:**
    - Based on anomaly score (0.0-1.0)
    - Configurable thresholds
    - Auto-escalation for HIGH/CRITICAL

    **Configuration:**
    - detection_algorithm: relative_deviation, z_score, mad
    - Thresholds and parameters per algorithm
    - Anomaly expiration period
    """

    def __init__(self, anomaly_config: Dict[str, Any]):
        """
        Initialize Anomaly Detection Agent with configuration.

        Args:
            anomaly_config: Configuration object (from config.anomaly)
        """
        self.config = anomaly_config
        self.detection_algorithm = anomaly_config.get(
            "anomaly_algorithm", "relative_deviation"
        )
        self.time_zone = anomaly_config.get("time_zone", "America/New_York")
        self.baseline_method = anomaly_config.get(
            "baseline_method", "weekday_hour_historical_mean_min3"
        )

        # Build algorithm-specific config
        self.detector_config = {
            "min_absolute_difference": anomaly_config.get(
                "min_absolute_difference", 3.0
            ),
            "min_relative_deviation": anomaly_config.get(
                "min_relative_deviation", 0.25
            ),
            "medium_threshold": anomaly_config.get("medium_threshold", 0.40),
            "high_threshold": anomaly_config.get("high_threshold", 0.60),
            "critical_threshold": anomaly_config.get("critical_threshold", 0.80),
            "z_score_threshold": anomaly_config.get("z_score_threshold", 2.5),
            "mad_threshold": anomaly_config.get("mad_threshold", 3.5),
            "anomaly_expiration_days": anomaly_config.get(
                "anomaly_expiration_days", 30
            ),
        }

        logger.info(
            f"Anomaly Agent initialized with algorithm: {self.detection_algorithm}, "
            f"timezone: {self.time_zone}"
        )

    def run(self, conn, agent_run_id: str) -> Dict[str, Any]:
        """
        Detect anomalies in station-hour metrics.

        **Execution Steps:**
        1. Validate that demand baselines exist
        2. For each metric with valid baseline:
           a. Load metric data (observed and expected)
           b. Run detector for pickups and returns
           c. Get or create anomaly lifecycle
           d. Update status if anomaly detected
           e. Insert/update anomaly record
        3. Cleanup expired anomalies
        4. Return execution summary

        Args:
            conn: PostgreSQL database connection
            agent_run_id: UUID of this agent run (for tracking)

        Returns:
            Dictionary with execution metrics
        """
        logger.info(f"Anomaly Detection Agent starting (run_id: {agent_run_id})")

        metrics = {
            "total_metrics_evaluated": 0,
            "anomalies_detected": 0,
            "anomalies_new": 0,
            "anomalies_active": 0,
            "anomalies_escalated": 0,
            "anomalies_expired": 0,
            "errors": [],
        }

        try:
            # Initialize lifecycle manager
            lifecycle_manager = AnomalyLifecycleManager(conn, self.detector_config)

            # Get detector
            detector = get_detector(self.detection_algorithm, self.detector_config)

            with conn.cursor() as cur:
                # Get metrics with valid baselines
                cur.execute(
                    """
                    SELECT
                        metric_id,
                        station_id,
                        bucket_start,
                        pickup_count,
                        return_count,
                        expected_pickups,
                        expected_returns,
                        EXTRACT(DOW FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS day_of_week,
                        EXTRACT(HOUR FROM (bucket_start AT TIME ZONE %s))::INTEGER
                            AS hour_of_day
                    FROM station_hourly_metrics
                    WHERE forecast_method = %s
                      AND expected_pickups IS NOT NULL
                      AND expected_returns IS NOT NULL
                    ORDER BY bucket_start DESC
                    LIMIT 10000
                    """,
                    (
                        self.time_zone,
                        self.time_zone,
                        self.baseline_method,
                    ),
                )

                metrics_data = cur.fetchall()
                metrics["total_metrics_evaluated"] = len(metrics_data)
                metrics["eligible_metrics"] = len(metrics_data)
                if not metrics_data:
                    raise ValueError("No metrics have demand baselines for the configured forecast method")

                logger.info(
                    f"Evaluating {len(metrics_data)} metrics with valid baselines"
                )

                # Process each metric
                for (
                    metric_id,
                    station_id,
                    bucket_start,
                    pickup_count,
                    return_count,
                    expected_pickups,
                    expected_returns,
                    dow,
                    hour,
                ) in metrics_data:

                    self._process_metric(
                        conn,
                        lifecycle_manager,
                        detector,
                        metric_id,
                        station_id,
                        bucket_start,
                        pickup_count,
                        return_count,
                        expected_pickups,
                        expected_returns,
                        dow,
                        hour,
                        agent_run_id,
                        metrics,
                    )

            # Cleanup expired anomalies
            expired_count = lifecycle_manager.cleanup_expired_anomalies()
            metrics["anomalies_expired"] = expired_count

            logger.info(
                f"Anomaly Agent complete: "
                f"{metrics['anomalies_detected']} anomalies detected, "
                f"{metrics['anomalies_expired']} expired"
            )

            return metrics

        except Exception as e:
            logger.error(f"Anomaly Agent failed: {e}")
            metrics["errors"].append(str(e))
            raise

    def _process_metric(
        self,
        conn,
        lifecycle_manager,
        detector,
        metric_id: int,
        station_id: str,
        bucket_start: datetime,
        observed_pickups: float,
        observed_returns: float,
        expected_pickups: float,
        expected_returns: float,
        dow: int,
        hour: int,
        agent_run_id: str,
        metrics: Dict[str, Any],
    ) -> None:
        """
        Process a single metric for anomalies.

        Args:
            conn: Database connection
            lifecycle_manager: Lifecycle manager instance
            detector: Anomaly detector
            metric_id: Metric ID
            station_id: Station ID
            ... (other parameters)
            metrics: Metrics dictionary to update
        """
        if not detector.can_detect(float(observed_pickups), float(expected_pickups)):
            raise ValueError(
                f"Anomaly algorithm {self.detection_algorithm} requires historical "
                "observations that this agent does not currently load"
            )
        # Detect pickups anomaly
        pickup_result = detector.detect(
            observed=float(observed_pickups),
            expected=float(expected_pickups),
        )

        # Detect returns anomaly
        return_result = detector.detect(
            observed=float(observed_returns),
            expected=float(expected_returns),
        )

        # Process pickup anomaly if detected
        if pickup_result.detected:
            self._handle_anomaly(
                conn,
                lifecycle_manager,
                metric_id,
                station_id,
                "pickup",
                pickup_result,
                observed_pickups,
                expected_pickups,
                agent_run_id,
                metrics,
            )

        # Process return anomaly if detected
        if return_result.detected:
            self._handle_anomaly(
                conn,
                lifecycle_manager,
                metric_id,
                station_id,
                "return",
                return_result,
                observed_returns,
                expected_returns,
                agent_run_id,
                metrics,
            )

    def _handle_anomaly(
        self,
        conn,
        lifecycle_manager,
        metric_id: int,
        station_id: str,
        dimension: str,  # "pickup" or "return"
        detection_result,
        observed: float,
        expected: float,
        agent_run_id: str,
        metrics: Dict[str, Any],
    ) -> None:
        """
        Handle a detected anomaly (update lifecycle, insert/update record).

        Args:
            conn: Database connection
            lifecycle_manager: Lifecycle manager
            metric_id: Metric ID
            station_id: Station ID
            dimension: "pickup" or "return"
            detection_result: DetectionResult from detector
            agent_run_id: Agent run ID
            metrics: Metrics to update
        """
        # Determine anomaly type
        anomaly_type = self._classify_anomaly(observed, expected, dimension)

        # Get or create lifecycle
        lifecycle = lifecycle_manager.get_or_create_lifecycle(
            metric_id,
            anomaly_type,
            station_id,
        )

        # Update on detection
        severity_str = detection_result.severity.value if detection_result.severity else "low"
        lifecycle_manager.update_on_detection(lifecycle, severity_str)

        # Preserve a separate anomaly observation for each agent run.
        with conn.cursor() as cursor:
            cursor.execute(
                """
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
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    station_id,
                    metric_id,
                    datetime.utcnow(),
                    anomaly_type,
                    observed,
                    expected,
                    detection_result.score,
                    severity_str,
                    detection_result.explanation,
                    Json(detection_result.evidence),
                    agent_run_id,
                ),
            )

        # Update metrics
        metrics["anomalies_detected"] += 1
        if lifecycle.is_new():
            metrics["anomalies_new"] += 1
        elif lifecycle.is_active():
            metrics["anomalies_active"] += 1
        if lifecycle.escalated:
            metrics["anomalies_escalated"] += 1

    def _classify_anomaly(self, observed: float, expected: float, dimension: str) -> str:
        return f"{dimension}_{'spike' if observed > expected else 'drop'}"