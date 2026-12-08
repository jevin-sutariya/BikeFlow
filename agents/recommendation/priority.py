"""
BikeFlow Station Priority Weighting System

Calculates dynamic station priority based on:
- Demand volume (historical pickups/returns)
- Anomaly severity and persistence
- Historical shortage/overflow patterns
- Geographic importance
- Forecast demand

Priority determines which stations get attention first for redistribution.

Usage:
    from agents.recommendation.priority import StationPriorityCalculator

    calculator = StationPriorityCalculator(config)
    priority = calculator.calculate_priority(
        station_id=station_id,
        demand_volume=1000,
        anomaly_severity="high",
        shortage_history=5,
        overflow_history=2
    )
"""

from dataclasses import dataclass
from typing import Dict, Any, Optional
from enum import Enum


class StationImportance(Enum):
    """Geographic/operational importance of station."""
    CRITICAL = "critical"  # Hub, major transit point
    HIGH = "high"  # Popular station
    MEDIUM = "medium"  # Regular station
    LOW = "low"  # Less critical


@dataclass
class StationPriority:
    """Calculated priority for a station."""
    station_id: str
    overall_score: float  # 0.0-100.0
    importance: StationImportance

    # Component scores (each 0-100)
    demand_score: float
    anomaly_score: float
    shortage_score: float
    overflow_score: float

    # Explanation
    explanation: str


class StationPriorityCalculator:
    """
    Calculates dynamic station priority for redistribution attention.

    **Scoring Components:**

    1. **Demand Score (25% weight)**
       - Based on historical pickup/return volume
       - Busier stations = higher score
       - Formula: volume / max_volume * 100

    2. **Anomaly Score (40% weight)**
       - Based on current anomaly severity
       - Multiple anomalies = higher score
       - Persistent anomalies = higher score
       - Formula: sum(severity_weights) * consecutive_count / max

    3. **Shortage Score (20% weight)**
       - Based on historical pickup drops (shortages)
       - Frequent shortages = higher score
       - Indicates unreliable bike availability
       - Formula: shortage_count / time_period * 100

    4. **Overflow Score (15% weight)**
       - Based on historical full capacity (overflows)
       - Frequent overflows = higher score
       - Indicates unreliable dock availability
       - Formula: overflow_count / time_period * 100

    **Final Priority:**
    ```
    overall_score = (
        (demand × 0.25) +
        (anomaly × 0.40) +
        (shortage × 0.20) +
        (overflow × 0.15)
    )

    If overall_score >= 75: CRITICAL
    If overall_score >= 50: HIGH
    If overall_score >= 25: MEDIUM
    Else: LOW
    ```
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize priority calculator.

        Args:
            config: Configuration with weighting parameters
        """
        self.config = config

        # Component weights
        self.demand_weight = config.get("demand_weight", 0.25)
        self.anomaly_weight = config.get("anomaly_weight", 0.40)
        self.shortage_weight = config.get("shortage_weight", 0.20)
        self.overflow_weight = config.get("overflow_weight", 0.15)

        # Thresholds
        self.critical_threshold = config.get("critical_threshold", 75)
        self.high_threshold = config.get("high_threshold", 50)
        self.medium_threshold = config.get("medium_threshold", 25)

        # Anomaly severity weights
        self.severity_weights = {
            "critical": 4.0,
            "high": 3.0,
            "medium": 2.0,
            "low": 1.0,
        }

    def calculate_priority(
        self,
        station_id: str,
        demand_volume: float,
        max_demand_volume: float = 10000,
        anomaly_severity: Optional[str] = None,
        anomaly_count: int = 0,
        consecutive_anomaly_detections: int = 0,
        shortage_history: int = 0,
        overflow_history: int = 0,
        days_analyzed: int = 30,
    ) -> StationPriority:
        """
        Calculate overall priority for a station.

        **Example:**
        ```
        Station A:
        - Demand: 500 pickups/day (vs 1000 max) → score 50
        - Current anomalies: 2 high severity → score 60
        - 3 shortages in 30 days → score 10
        - 1 overflow in 30 days → score 3

        overall = (50×0.25) + (60×0.40) + (10×0.20) + (3×0.15)
                = 12.5 + 24 + 2 + 0.45
                = 38.95 → MEDIUM priority
        ```

        Args:
            station_id: Station ID
            demand_volume: Average daily pickups + returns
            max_demand_volume: Maximum volume in system (for normalization)
            anomaly_severity: Current anomaly severity (critical/high/medium/low)
            anomaly_count: Number of active anomalies
            consecutive_anomaly_detections: Streak of consecutive detections
            shortage_history: Times empty in period
            overflow_history: Times full in period
            days_analyzed: Time period for shortage/overflow (default: 30)

        Returns:
            StationPriority with scores and explanation
        """
        # Calculate demand score (0-100)
        demand_score = min(100, (demand_volume / max(max_demand_volume, 1)) * 100)

        # Calculate anomaly score (0-100)
        anomaly_score = 0.0
        if anomaly_severity or anomaly_count > 0:
            # Base score from severity
            if anomaly_severity:
                severity_score = self.severity_weights.get(anomaly_severity, 1.0)
            else:
                severity_score = 1.0

            # Multiply by count and consecutive count
            anomaly_score = min(
                100,
                (
                    severity_score * anomaly_count * 10
                    + consecutive_anomaly_detections * 5
                ),
            )

        # Calculate shortage score (0-100)
        shortage_score = 0.0
        if shortage_history > 0 and days_analyzed > 0:
            shortage_score = min(100, (shortage_history / days_analyzed) * 100)

        # Calculate overflow score (0-100)
        overflow_score = 0.0
        if overflow_history > 0 and days_analyzed > 0:
            overflow_score = min(100, (overflow_history / days_analyzed) * 100)

        # Calculate weighted overall score
        overall_score = (
            (demand_score * self.demand_weight)
            + (anomaly_score * self.anomaly_weight)
            + (shortage_score * self.shortage_weight)
            + (overflow_score * self.overflow_weight)
        )

        # Determine importance level
        if overall_score >= self.critical_threshold:
            importance = StationImportance.CRITICAL
        elif overall_score >= self.high_threshold:
            importance = StationImportance.HIGH
        elif overall_score >= self.medium_threshold:
            importance = StationImportance.MEDIUM
        else:
            importance = StationImportance.LOW

        # Build explanation
        components = []
        if demand_score > 0:
            components.append(f"demand ({demand_score:.0f})")
        if anomaly_score > 0:
            components.append(f"anomaly ({anomaly_score:.0f})")
        if shortage_score > 0:
            components.append(f"shortage ({shortage_score:.0f})")
        if overflow_score > 0:
            components.append(f"overflow ({overflow_score:.0f})")

        explanation = (
            f"Priority {importance.value} based on: "
            f"{', '.join(components) if components else 'baseline demand'}"
        )

        return StationPriority(
            station_id=station_id,
            overall_score=overall_score,
            importance=importance,
            demand_score=demand_score,
            anomaly_score=anomaly_score,
            shortage_score=shortage_score,
            overflow_score=overflow_score,
            explanation=explanation,
        )

    def scale_score_for_pair_selection(
        self,
        source_priority: StationPriority,
        target_priority: StationPriority,
    ) -> float:
        """
        Calculate combined pair score considering both stations.

        **Logic:**
        - Target priority (shortage) is more important than source (surplus)
        - Pair score = (target_score * 0.6) + (source_score * 0.4)
        - Prioritize fixing shortages over clearing surpluses

        Args:
            source_priority: Priority of surplus station
            target_priority: Priority of deficit station

        Returns:
            Pair score (0-100)
        """
        pair_score = (target_priority.overall_score * 0.6) + (
            source_priority.overall_score * 0.4
        )
        return min(100, pair_score)
