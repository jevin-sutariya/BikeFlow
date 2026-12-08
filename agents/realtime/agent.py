"""Real-Time Integration Agent (Phase 7).

Continuously monitors live Citi Bike data and:
1. Fetches current station status
2. Detects significant changes (shortages, overflows, etc.)
3. Tracks route execution progress
4. Triggers dynamic re-routing when needed
5. Updates operational dashboards

Runs as continuous polling loop or event-driven handler.
"""

from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta
import time
import threading

from config import get_config
from utils import get_logger
from database.connection import transaction
from agents.realtime.api_client import CitiBikeAPIClient
from agents.realtime.metrics import RealTimeMetricsHandler, ChangeType
from agents.realtime.execution_tracker import ExecutionTracker
from agents.routing import RouteOptimizationAgent

logger = get_logger(__name__)


class RealTimeIntegrationAgent:
    """Integrates live data and enables dynamic optimization."""

    def __init__(
        self,
        time_zone: str = "America/New_York",
        polling_interval_seconds: int = 30,
        reoptimize_on_critical_change: bool = True,
        critical_change_severity: float = 0.7,
    ):
        """Initialize real-time agent.

        Args:
            time_zone: Timezone for timestamps
            polling_interval_seconds: How often to fetch live data
            reoptimize_on_critical_change: Whether to re-optimize routes on critical changes
            critical_change_severity: Severity threshold for triggering re-optimization
        """
        self.time_zone = time_zone
        self.polling_interval_seconds = polling_interval_seconds
        self.reoptimize_on_critical_change = reoptimize_on_critical_change
        self.critical_change_severity = critical_change_severity

        # Initialize components
        self.api_client = CitiBikeAPIClient()
        self.metrics_handler = RealTimeMetricsHandler(change_detection_enabled=True)
        self.execution_tracker = ExecutionTracker()

        # State
        self.is_running = False
        self.polling_thread: Optional[threading.Thread] = None
        self.last_poll_time: Optional[datetime] = None
        self.last_reoptimization_time: Optional[datetime] = None

    def start_polling(self) -> None:
        """Start continuous polling of live data in background thread."""
        if self.is_running:
            logger.warning("Polling already running")
            return

        self.is_running = True
        self.polling_thread = threading.Thread(target=self._polling_loop, daemon=True)
        self.polling_thread.start()
        logger.info(f"Started real-time polling (interval: {self.polling_interval_seconds}s)")

    def stop_polling(self) -> None:
        """Stop continuous polling."""
        self.is_running = False
        if self.polling_thread:
            self.polling_thread.join(timeout=5)
            self.polling_thread = None
        logger.info("Stopped real-time polling")

    def _polling_loop(self) -> None:
        """Main polling loop (runs in background thread)."""
        while self.is_running:
            try:
                self.poll_once()
            except Exception as e:
                logger.error(f"Error in polling loop: {e}", exc_info=True)

            # Sleep until next poll
            time.sleep(self.polling_interval_seconds)

    def poll_once(self) -> Dict[str, Any]:
        """Perform one poll of live data.

        Returns:
            Summary dict with changes detected and actions taken
        """
        self.last_poll_time = datetime.utcnow()
        logger.debug("Polling live station data")

        # 1. Fetch current station status
        stations = self.api_client.get_all_stations()
        if not stations:
            logger.warning("No station data available")
            return {
                "timestamp": self.last_poll_time.isoformat(),
                "stations_fetched": 0,
                "changes_detected": 0,
                "actions_taken": [],
            }

        # 2. Process snapshot and detect changes
        changes = self.metrics_handler.process_snapshot(stations)

        # 3. Identify critical changes
        critical_changes = [
            c for c in changes if c.severity >= self.critical_change_severity
        ]

        # 4. Determine actions
        actions = []

        # Action: Alert on critical changes
        if critical_changes:
            logger.warning(
                f"Critical changes detected: {len(critical_changes)} stations"
            )
            for change in critical_changes:
                logger.warning(f"  {change.change_type.value}: {change.description}")
                actions.append(
                    {
                        "type": "alert",
                        "station_id": change.station_id,
                        "change": change.change_type.value,
                        "severity": change.severity,
                    }
                )

        # Action: Trigger re-optimization if needed
        if (
            self.reoptimize_on_critical_change
            and critical_changes
            and self._should_reoptimize()
        ):
            logger.info("Triggering dynamic re-optimization due to critical changes")
            actions.append(
                {
                    "type": "reoptimize_routes",
                    "critical_stations": [c.station_id for c in critical_changes],
                    "timestamp": datetime.utcnow().isoformat(),
                }
            )

        return {
            "timestamp": self.last_poll_time.isoformat(),
            "stations_fetched": len(stations),
            "changes_detected": len(changes),
            "critical_changes": len(critical_changes),
            "actions_taken": actions,
        }

    def _should_reoptimize(self) -> bool:
        """Check if re-optimization should be triggered.

        Returns True if:
        - No re-optimization in last 10 minutes, AND
        - There are active routes
        """
        if not self.execution_tracker.active_routes:
            return False

        if self.last_reoptimization_time is None:
            return True

        time_since_last = datetime.utcnow() - self.last_reoptimization_time
        return time_since_last > timedelta(minutes=10)

    def get_operational_status(self) -> Dict[str, Any]:
        """Get current operational status for dashboard.

        Returns:
            Status dict with live metrics and route progress
        """
        critical_stations = self.metrics_handler.get_critical_stations()
        active_routes = self.execution_tracker.get_active_routes()

        return {
            "timestamp": datetime.utcnow().isoformat(),
            "last_poll": self.last_poll_time.isoformat() if self.last_poll_time else None,
            "is_polling": self.is_running,
            "critical_stations": list(critical_stations),
            "critical_stations_count": len(critical_stations),
            "active_routes": len(active_routes),
            "recent_changes": [
                c.to_dict()
                for c in self.metrics_handler.detected_changes[-10:]  # Last 10 changes
            ],
            "route_summary": self.execution_tracker.get_route_summary(),
        }

    def store_metrics_snapshot(self, conn, run_id: str) -> int:
        """Store current metrics snapshot in database.

        Args:
            conn: Database connection
            run_id: Real-time run ID

        Returns:
            Number of metrics stored
        """
        stations = self.api_client.get_all_stations()
        if not stations:
            return 0

        count = 0
        with transaction(conn) as cursor:
            for station in stations:
                cursor.execute(
                    """
                    INSERT INTO realtime_metrics (
                        station_id,
                        available_bikes,
                        available_docks,
                        occupancy_percent,
                        is_operational,
                        metrics_timestamp,
                        agent_run_id
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        station.station_id,
                        station.available_bikes,
                        station.available_docks,
                        round(station.occupancy_percent, 1),
                        station.is_installed and station.is_renting and station.is_returning,
                        station.last_updated,
                        run_id,
                    ),
                )
                count += cursor.rowcount

        logger.info(f"Stored {count} real-time metrics")
        return count

    def store_detected_changes(self, conn, run_id: str) -> int:
        """Store detected changes in database.

        Args:
            conn: Database connection
            run_id: Real-time run ID

        Returns:
            Number of changes stored
        """
        from psycopg2.extras import Json

        count = 0
        with transaction(conn) as cursor:
            for change in self.metrics_handler.detected_changes:
                evidence = {
                    "change_type": change.change_type.value,
                    "severity": change.severity,
                    "previous_bikes": change.previous_state.available_bikes
                    if change.previous_state
                    else None,
                    "current_bikes": change.current_state.available_bikes,
                    "previous_occupancy": round(
                        change.previous_state.occupancy_percent, 1
                    )
                    if change.previous_state
                    else None,
                    "current_occupancy": round(change.current_state.occupancy_percent, 1),
                }

                cursor.execute(
                    """
                    INSERT INTO realtime_changes (
                        station_id,
                        change_type,
                        severity,
                        description,
                        evidence,
                        agent_run_id
                    ) VALUES (%s, %s, %s, %s, %s, %s)
                    """,
                    (
                        change.station_id,
                        change.change_type.value,
                        round(change.severity, 2),
                        change.description,
                        Json(evidence),
                        run_id,
                    ),
                )
                count += cursor.rowcount

        logger.info(f"Stored {count} detected changes")
        return count
