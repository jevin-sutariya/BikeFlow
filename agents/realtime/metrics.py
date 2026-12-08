"""Real-time metrics collection and change detection.

Tracks live station data and detects significant changes:
- Sudden demand spikes (many pickups)
- Supply drops (few bikes available)
- Station status changes (offline, full, empty)

Used to trigger dynamic re-routing and re-optimization.
"""

from typing import Dict, List, Optional, Any, Set
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from utils import get_logger
from agents.realtime.api_client import StationStatus

logger = get_logger(__name__)


class ChangeType(Enum):
    """Type of significant change detected."""
    SEVERE_SHORTAGE = "severe_shortage"  # <5% availability
    SEVERE_OVERFLOW = "severe_overflow"  # >95% occupancy
    RAPID_DEPLETION = "rapid_depletion"  # Lost 20+ bikes in 5 min
    RAPID_ACCUMULATION = "rapid_accumulation"  # Gained 20+ bikes in 5 min
    STATUS_CHANGE = "status_change"  # Went offline/online
    OCCUPANCY_CHANGE = "occupancy_change"  # Major occupancy shift


@dataclass
class MetricsSnapshot:
    """Station metrics at a point in time."""
    station_id: str
    timestamp: datetime
    available_bikes: int
    available_docks: int
    total_docks: int
    occupancy_percent: float
    is_operational: bool


@dataclass
class StationMetricsHistory:
    """Historical metrics for a station."""
    station_id: str
    snapshots: List[MetricsSnapshot] = field(default_factory=list)
    max_history_size: int = 100  # Keep last 100 snapshots (~30 min at 20s intervals)

    def add_snapshot(self, snapshot: MetricsSnapshot) -> None:
        """Add a new snapshot."""
        self.snapshots.append(snapshot)
        # Remove old snapshots if exceeding max
        if len(self.snapshots) > self.max_history_size:
            self.snapshots = self.snapshots[-self.max_history_size :]

    def get_recent(self, minutes: int = 5) -> List[MetricsSnapshot]:
        """Get snapshots from last N minutes."""
        cutoff = snapshot.timestamp - timedelta(minutes=minutes)
        return [s for s in self.snapshots if s.timestamp >= cutoff]

    def latest(self) -> Optional[MetricsSnapshot]:
        """Get most recent snapshot."""
        return self.snapshots[-1] if self.snapshots else None

    def oldest(self) -> Optional[MetricsSnapshot]:
        """Get oldest snapshot."""
        return self.snapshots[0] if self.snapshots else None


@dataclass
class DetectedChange:
    """A significant change detected at a station."""
    station_id: str
    change_type: ChangeType
    detected_at: datetime
    severity: float  # 0.0-1.0
    description: str
    previous_state: Optional[MetricsSnapshot]
    current_state: MetricsSnapshot

    def to_dict(self) -> Dict[str, Any]:
        """Export as dictionary."""
        return {
            "station_id": self.station_id,
            "change_type": self.change_type.value,
            "severity": round(self.severity, 2),
            "description": self.description,
            "detected_at": self.detected_at.isoformat(),
            "current_bikes": self.current_state.available_bikes,
            "current_occupancy": round(self.current_state.occupancy_percent, 1),
        }


class RealTimeMetricsHandler:
    """Track live metrics and detect significant changes."""

    def __init__(self, change_detection_enabled: bool = True):
        """Initialize metrics handler.

        Args:
            change_detection_enabled: Whether to detect and report changes
        """
        self.change_detection_enabled = change_detection_enabled
        self.station_histories: Dict[str, StationMetricsHistory] = {}
        self.detected_changes: List[DetectedChange] = []
        self.last_snapshot_time: Optional[datetime] = None

    def process_snapshot(self, stations: List[StationStatus]) -> List[DetectedChange]:
        """Process a snapshot of live station data.

        Args:
            stations: List of current station statuses

        Returns:
            List of significant changes detected
        """
        changes = []
        self.last_snapshot_time = datetime.utcnow()

        for station in stations:
            # Create snapshot
            snapshot = MetricsSnapshot(
                station_id=station.station_id,
                timestamp=self.last_snapshot_time,
                available_bikes=station.available_bikes,
                available_docks=station.available_docks,
                total_docks=station.total_docks,
                occupancy_percent=station.occupancy_percent,
                is_operational=(
                    station.is_installed
                    and station.is_renting
                    and station.is_returning
                ),
            )

            # Get or create history
            if station.station_id not in self.station_histories:
                self.station_histories[station.station_id] = StationMetricsHistory(
                    station_id=station.station_id
                )

            history = self.station_histories[station.station_id]
            previous = history.latest()

            # Add snapshot to history
            history.add_snapshot(snapshot)

            # Detect changes
            if self.change_detection_enabled and previous:
                detected = self._detect_changes(previous, snapshot)
                changes.extend(detected)

        self.detected_changes.extend(changes)
        logger.info(f"Detected {len(changes)} significant changes")
        return changes

    def _detect_changes(
        self, previous: MetricsSnapshot, current: MetricsSnapshot
    ) -> List[DetectedChange]:
        """Detect significant changes between snapshots.

        Args:
            previous: Previous snapshot
            current: Current snapshot

        Returns:
            List of DetectedChange objects
        """
        changes = []

        # Severe shortage: <5% availability
        if (
            current.available_bikes <= 2
            and current.available_bikes < previous.available_bikes
        ):
            changes.append(
                DetectedChange(
                    station_id=current.station_id,
                    change_type=ChangeType.SEVERE_SHORTAGE,
                    detected_at=current.timestamp,
                    severity=1.0 - (current.available_bikes / 10.0),  # Higher severity for fewer bikes
                    description=f"Severe shortage: only {current.available_bikes} bikes available",
                    previous_state=previous,
                    current_state=current,
                )
            )

        # Severe overflow: >95% occupancy
        if current.occupancy_percent > 95:
            changes.append(
                DetectedChange(
                    station_id=current.station_id,
                    change_type=ChangeType.SEVERE_OVERFLOW,
                    detected_at=current.timestamp,
                    severity=(current.occupancy_percent - 95) / 5,  # 0-1 as occupancy goes 95-100
                    description=f"Severe overflow: {current.occupancy_percent:.0f}% full",
                    previous_state=previous,
                    current_state=current,
                )
            )

        # Rapid depletion: Lost 20+ bikes in 5 minutes
        recent = self.station_histories[current.station_id].get_recent(minutes=5)
        if len(recent) > 1:
            oldest_in_window = recent[0]
            bike_loss = oldest_in_window.available_bikes - current.available_bikes
            if bike_loss >= 20:
                changes.append(
                    DetectedChange(
                        station_id=current.station_id,
                        change_type=ChangeType.RAPID_DEPLETION,
                        detected_at=current.timestamp,
                        severity=min(1.0, bike_loss / 50),  # 1.0 at 50+ bikes lost
                        description=f"Rapid depletion: lost {bike_loss} bikes in 5 min",
                        previous_state=oldest_in_window,
                        current_state=current,
                    )
                )

            # Rapid accumulation: Gained 20+ bikes in 5 minutes
            bike_gain = current.available_bikes - oldest_in_window.available_bikes
            if bike_gain >= 20:
                changes.append(
                    DetectedChange(
                        station_id=current.station_id,
                        change_type=ChangeType.RAPID_ACCUMULATION,
                        detected_at=current.timestamp,
                        severity=min(1.0, bike_gain / 50),  # 1.0 at 50+ bikes gained
                        description=f"Rapid accumulation: gained {bike_gain} bikes in 5 min",
                        previous_state=oldest_in_window,
                        current_state=current,
                    )
                )

        # Status change
        if previous.is_operational and not current.is_operational:
            changes.append(
                DetectedChange(
                    station_id=current.station_id,
                    change_type=ChangeType.STATUS_CHANGE,
                    detected_at=current.timestamp,
                    severity=1.0,
                    description="Station went offline",
                    previous_state=previous,
                    current_state=current,
                )
            )

        elif not previous.is_operational and current.is_operational:
            changes.append(
                DetectedChange(
                    station_id=current.station_id,
                    change_type=ChangeType.STATUS_CHANGE,
                    detected_at=current.timestamp,
                    severity=0.5,
                    description="Station came back online",
                    previous_state=previous,
                    current_state=current,
                )
            )

        return changes

    def get_critical_stations(self, severity_threshold: float = 0.7) -> Set[str]:
        """Get stations with critical issues.

        Args:
            severity_threshold: Minimum severity to consider critical

        Returns:
            Set of critical station IDs
        """
        critical = set()
        for change in self.detected_changes:
            if change.severity >= severity_threshold:
                # Keep only recent changes (last 30 minutes)
                if datetime.utcnow() - change.detected_at < timedelta(minutes=30):
                    critical.add(change.station_id)
        return critical

    def clear_old_changes(self, minutes: int = 30) -> None:
        """Remove old detected changes.

        Args:
            minutes: Keep changes from last N minutes only
        """
        cutoff = datetime.utcnow() - timedelta(minutes=minutes)
        self.detected_changes = [
            c for c in self.detected_changes if c.detected_at >= cutoff
        ]
