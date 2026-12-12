"""
BikeFlow Anomaly Lifecycle Management

Manages anomaly deduplication and status tracking to prevent duplicate
alerts and enable anomaly resolution workflows.

Anomaly Lifecycle:
  NEW → ACTIVE → (ESCALATED) → RESOLVED → EXPIRED

- NEW: Detected in current run
- ACTIVE: Persistent over multiple observations
- ESCALATED: Related to high-priority stations
- RESOLVED: Manually or operationally addressed
- EXPIRED: Old anomaly, no longer relevant

Usage:
    from anomaly.lifecycle import AnomalyLifecycleManager

    manager = AnomalyLifecycleManager(conn, config)
    lifecycle = manager.get_or_create_lifecycle(metric_id, anomaly_type)
    lifecycle.detect(severity)  # Update status based on current detection
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, Any, Optional, List
from enum import Enum

from utils import get_logger

logger = get_logger(__name__)


class AnomalyStatus(Enum):
    """Status of an anomaly in its lifecycle."""
    NEW = "new"
    ACTIVE = "active"
    ESCALATED = "escalated"
    RESOLVED = "resolved"
    EXPIRED = "expired"


@dataclass
class AnomalyLifecycle:
    """Tracks the lifecycle of a detected anomaly."""
    anomaly_id: int
    metric_id: int
    anomaly_type: str

    # Lifecycle tracking
    status: AnomalyStatus
    first_detected_at: datetime
    last_seen_at: datetime
    consecutive_detections: int

    # Resolution
    resolved_at: Optional[datetime] = None
    resolved_by: Optional[str] = None
    resolution_notes: Optional[str] = None

    # Escalation
    escalated: bool = False
    escalated_at: Optional[datetime] = None

    # Expiration
    expires_at: Optional[datetime] = None

    def is_new(self) -> bool:
        """Is this anomaly newly detected (first detection)."""
        return self.status == AnomalyStatus.NEW

    def is_active(self) -> bool:
        """Is anomaly actively being detected."""
        return self.status == AnomalyStatus.ACTIVE

    def is_resolved(self) -> bool:
        """Has anomaly been resolved."""
        return self.status == AnomalyStatus.RESOLVED

    def is_expired(self) -> bool:
        """Has anomaly expired (too old)."""
        return self.status == AnomalyStatus.EXPIRED or (
            self.expires_at and datetime.utcnow() > self.expires_at
        )

    def days_since_first_detection(self) -> float:
        """Days since anomaly was first detected."""
        return (datetime.utcnow() - self.first_detected_at).total_seconds() / 86400

    def days_since_last_seen(self) -> float:
        """Days since anomaly was last detected."""
        return (datetime.utcnow() - self.last_seen_at).total_seconds() / 86400


class AnomalyLifecycleManager:
    """
    Manages anomaly deduplication and lifecycle.

    Prevents duplicate alerts for the same anomaly by:
    1. Tracking existing anomalies by (metric, type)
    2. Updating status when anomaly re-detected
    3. Expiring old anomalies automatically
    4. Supporting manual resolution

    **Benefits:**
    - No duplicate alerts for persistent anomalies
    - Track anomaly persistence (how many observations)
    - Support operational resolution workflow
    - Automatic cleanup of old anomalies
    """

    def __init__(self, conn, config: Dict[str, Any]):
        """
        Initialize lifecycle manager.

        Args:
            conn: PostgreSQL database connection
            config: Configuration dictionary with:
                - anomaly_expiration_days: Days before anomaly expires
                - consecutive_threshold: Detections before marking ACTIVE
        """
        self.conn = conn
        self.config = config
        self.expiration_days = config.get("anomaly_expiration_days", 30)
        self.consecutive_threshold = config.get("consecutive_threshold", 3)

    def get_or_create_lifecycle(
        self,
        metric_id: int,
        anomaly_type: str,
        station_id: str,
    ) -> AnomalyLifecycle:
        """
        Get existing anomaly lifecycle or create new one.

        **Logic:**
        1. Check if anomaly exists for (metric_id, type)
        2. If not expired: return existing
        3. If expired: create new (reset counter)
        4. If not found: create new

        Args:
            metric_id: Station hourly metric ID
            anomaly_type: Type of anomaly (pickup_spike, etc.)
            station_id: Station ID

        Returns:
            AnomalyLifecycle object
        """
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                (f"anomaly-lifecycle:{metric_id}:{anomaly_type}",),
            )
            # Look for recent anomaly of same type for same metric
            cur.execute(
                """
                SELECT
                    anomaly_id,
                    detected_at,
                    status,
                    consecutive_count,
                    escalated
                FROM anomaly_lifecycles
                WHERE metric_id = %s
                  AND anomaly_type = %s
                ORDER BY detected_at DESC
                LIMIT 1
                """,
                (metric_id, anomaly_type),
            )

            existing = cur.fetchone()

            if existing:
                anomaly_id, first_detected, status, consecutive, escalated = existing

                # Check if expired
                days_old = (datetime.utcnow() - first_detected).days
                if days_old > self.expiration_days:
                    # Create new record (old one has expired)
                    return self._create_new_lifecycle(
                        metric_id, anomaly_type, station_id
                    )

                # Return existing
                return AnomalyLifecycle(
                    anomaly_id=anomaly_id,
                    metric_id=metric_id,
                    anomaly_type=anomaly_type,
                    status=AnomalyStatus(status),
                    first_detected_at=first_detected,
                    last_seen_at=datetime.utcnow(),
                    consecutive_detections=consecutive,
                    escalated=escalated,
                )
            else:
                # Create new record
                return self._create_new_lifecycle(
                    metric_id, anomaly_type, station_id
                )

    def _create_new_lifecycle(
        self,
        metric_id: int,
        anomaly_type: str,
        station_id: str,
    ) -> AnomalyLifecycle:
        """Create a brand new anomaly lifecycle record."""
        now = datetime.utcnow()
        expires_at = now + timedelta(days=self.expiration_days)

        with self.conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO anomaly_lifecycles (
                    metric_id,
                    station_id,
                    anomaly_type,
                    detected_at,
                    status,
                    consecutive_count,
                    expires_at
                ) VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING anomaly_id
                """,
                (
                    metric_id,
                    station_id,
                    anomaly_type,
                    now,
                    AnomalyStatus.NEW.value,
                    0,
                    expires_at,
                ),
            )

            anomaly_id = cur.fetchone()[0]

        logger.info(
            f"Created new anomaly lifecycle: "
            f"{station_id}/{anomaly_type} (ID: {anomaly_id})"
        )

        return AnomalyLifecycle(
            anomaly_id=anomaly_id,
            metric_id=metric_id,
            anomaly_type=anomaly_type,
            status=AnomalyStatus.NEW,
            first_detected_at=now,
            last_seen_at=now,
            consecutive_detections=0,
            expires_at=expires_at,
        )

    def update_on_detection(
        self,
        lifecycle: AnomalyLifecycle,
        severity: str,
    ) -> None:
        """
        Update lifecycle when anomaly is detected.

        **Status Transitions:**
        - NEW → ACTIVE after consecutive_threshold detections
        - Increment consecutive count
        - Update last_seen_at
        - Auto-escalate if severity is HIGH or CRITICAL

        Args:
            lifecycle: AnomalyLifecycle to update
            severity: "low", "medium", "high", "critical"
        """
        consecutive = lifecycle.consecutive_detections + 1
        new_status = lifecycle.status

        # Promote to ACTIVE after threshold
        if lifecycle.is_new() and consecutive >= self.consecutive_threshold:
            new_status = AnomalyStatus.ACTIVE
            logger.info(
                f"Anomaly {lifecycle.anomaly_id} promoted to ACTIVE "
                f"({consecutive} detections)"
            )

        # Auto-escalate if severe
        escalated = lifecycle.escalated
        if severity in ["high", "critical"] and not escalated:
            escalated = True
            new_status = AnomalyStatus.ESCALATED
            logger.warning(
                f"Anomaly {lifecycle.anomaly_id} escalated due to {severity} severity"
            )

        # Update database
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE anomaly_lifecycles
                SET
                    status = %s,
                    consecutive_count = %s,
                    last_seen_at = %s,
                    escalated = %s,
                    escalated_at = CASE
                        WHEN escalated = false AND %s = true THEN %s
                        ELSE escalated_at
                    END
                WHERE anomaly_id = %s
                """,
                (
                    new_status.value,
                    consecutive,
                    datetime.utcnow(),
                    escalated,
                    escalated,
                    datetime.utcnow(),
                    lifecycle.anomaly_id,
                ),
            )

        lifecycle.status = new_status
        lifecycle.consecutive_detections = consecutive
        lifecycle.escalated = escalated

    def mark_resolved(
        self,
        lifecycle: AnomalyLifecycle,
        resolved_by: str = "system",
        notes: Optional[str] = None,
    ) -> None:
        """
        Mark anomaly as resolved (operator action or automatic).

        Args:
            lifecycle: AnomalyLifecycle to resolve
            resolved_by: Who resolved it ("system", "operator", etc.)
            notes: Optional resolution notes
        """
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE anomaly_lifecycles
                SET
                    status = %s,
                    resolved_at = %s,
                    resolved_by = %s,
                    resolution_notes = %s
                WHERE anomaly_id = %s
                """,
                (
                    AnomalyStatus.RESOLVED.value,
                    datetime.utcnow(),
                    resolved_by,
                    notes,
                    lifecycle.anomaly_id,
                ),
            )


        logger.info(
            f"Anomaly {lifecycle.anomaly_id} marked resolved by {resolved_by}"
        )

    def mark_expired(self, lifecycle: AnomalyLifecycle) -> None:
        """
        Mark anomaly as expired (auto-cleanup).

        Args:
            lifecycle: AnomalyLifecycle to expire
        """
        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE anomaly_lifecycles
                SET status = %s
                WHERE anomaly_id = %s
                """,
                (AnomalyStatus.EXPIRED.value, lifecycle.anomaly_id),
            )


        logger.info(f"Anomaly {lifecycle.anomaly_id} marked expired")

    def cleanup_expired_anomalies(self) -> int:
        """
        Find and mark anomalies as expired if beyond retention period.

        Returns:
            Number of anomalies marked as expired
        """
        cutoff_date = datetime.utcnow() - timedelta(days=self.expiration_days)

        with self.conn.cursor() as cur:
            cur.execute(
                """
                UPDATE anomaly_lifecycles
                SET status = %s
                WHERE status NOT IN (%s, %s)
                  AND detected_at < %s
                RETURNING anomaly_id
                """,
                (
                    AnomalyStatus.EXPIRED.value,
                    AnomalyStatus.RESOLVED.value,
                    AnomalyStatus.EXPIRED.value,
                    cutoff_date,
                ),
            )

            expired_ids = [row[0] for row in cur.fetchall()]

        if expired_ids:
            logger.info(f"Marked {len(expired_ids)} anomalies as expired")

        return len(expired_ids)

    def get_active_anomalies(self, station_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        Get list of active (unresolved) anomalies.

        Args:
            station_id: Optional filter by station

        Returns:
            List of active anomalies
        """
        with self.conn.cursor() as cur:
            if station_id:
                cur.execute(
                    """
                    SELECT
                        anomaly_id,
                        station_id,
                        anomaly_type,
                        status,
                        detected_at,
                        consecutive_count,
                        escalated
                    FROM anomaly_lifecycles
                    WHERE station_id = %s
                      AND status IN (%s, %s, %s)
                    ORDER BY detected_at DESC
                    """,
                    (
                        station_id,
                        AnomalyStatus.NEW.value,
                        AnomalyStatus.ACTIVE.value,
                        AnomalyStatus.ESCALATED.value,
                    ),
                )
            else:
                cur.execute(
                    """
                    SELECT
                        anomaly_id,
                        station_id,
                        anomaly_type,
                        status,
                        detected_at,
                        consecutive_count,
                        escalated
                    FROM anomaly_lifecycles
                    WHERE status IN (%s, %s, %s)
                    ORDER BY detected_at DESC
                    """,
                    (
                        AnomalyStatus.NEW.value,
                        AnomalyStatus.ACTIVE.value,
                        AnomalyStatus.ESCALATED.value,
                    ),
                )

            results = []
            for row in cur.fetchall():
                results.append({
                    "anomaly_id": row[0],
                    "station_id": row[1],
                    "anomaly_type": row[2],
                    "status": row[3],
                    "detected_at": row[4],
                    "consecutive_detections": row[5],
                    "escalated": row[6],
                })

            return results