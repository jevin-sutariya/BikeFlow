"""
BikeFlow Anomaly Detection Strategies (Strategy Pattern)

Provides pluggable anomaly detection algorithms for identifying unusual
station behavior (spikes, drops, imbalances).

Each strategy implements the same interface, allowing runtime selection
based on data characteristics and configuration.

Usage:
    from anomaly.strategies import get_detector

    detector = get_detector("relative_deviation", config)
    anomalies = detector.detect(metric, baseline, context)
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime
from enum import Enum
import math

from utils import get_logger

logger = get_logger(__name__)


class AnomalyType(Enum):
    """Types of anomalies detected."""
    PICKUP_SPIKE = "pickup_spike"
    PICKUP_DROP = "pickup_drop"
    RETURN_SPIKE = "return_spike"
    RETURN_DROP = "return_drop"
    NET_FLOW_IMBALANCE = "net_flow_imbalance"
    SUDDEN_INACTIVITY = "sudden_inactivity"


class Severity(Enum):
    """Anomaly severity levels."""
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


@dataclass
class AnomalyContext:
    """Context for anomaly detection."""
    station_id: str
    metric_id: int
    bucket_start: datetime
    day_of_week: int
    hour_of_day: int
    timezone: str = "America/New_York"


@dataclass
class DetectionResult:
    """Result of anomaly detection for one dimension (pickups or returns)."""
    detected: bool
    anomaly_type: Optional[AnomalyType]
    severity: Optional[Severity]
    score: float  # 0.0-1.0
    absolute_difference: float
    relative_deviation: float
    explanation: str
    evidence: Dict[str, Any]
    algorithm: str
    model_version: str = "1.0"


class AnomalyDetectionStrategy(ABC):
    """
    Abstract base class for anomaly detection strategies.

    All detection strategies must implement this interface to be
    pluggable into the Anomaly Detection Agent.

    Design principle:
        Each strategy focuses on ONE detection approach.
        Configuration and data loading are handled by the caller.
        Strategies are stateless (pure functions over metrics).
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize strategy with configuration.

        Args:
            config: Strategy-specific configuration dictionary
        """
        self.config = config
        self.name = self.__class__.__name__
        self.model_version = "1.0"

    @abstractmethod
    def can_detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> bool:
        """
        Determine if this strategy can detect anomalies with available data.

        Args:
            observed: Current observed value
            expected: Expected baseline value
            historical_values: Optional historical observations
            context: Detection context

        Returns:
            bool: Whether strategy can detect with this data
        """
        pass

    @abstractmethod
    def detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> DetectionResult:
        """
        Detect anomaly and determine severity.

        Args:
            observed: Current observed value
            expected: Expected baseline value
            historical_values: Optional historical observations for analysis
            context: Detection context

        Returns:
            DetectionResult with severity and explanation
        """
        pass

    @abstractmethod
    def get_metadata(self) -> Dict[str, Any]:
        """
        Return strategy-specific metadata and configuration.

        Used for logging, debugging, and model versioning.

        Returns:
            Dictionary with strategy details
        """
        pass

    def _classify_anomaly(
        self,
        observed: float,
        expected: float,
        dimension: str,  # "pickups" or "returns"
    ) -> AnomalyType:
        """
        Classify anomaly type based on direction.

        Args:
            observed: Current value
            expected: Expected value
            dimension: "pickups" or "returns"

        Returns:
            AnomalyType (spike or drop)
        """
        if dimension == "pickups":
            return (
                AnomalyType.PICKUP_SPIKE if observed > expected
                else AnomalyType.PICKUP_DROP
            )
        else:  # returns
            return (
                AnomalyType.RETURN_SPIKE if observed > expected
                else AnomalyType.RETURN_DROP
            )

    def _calculate_severity(self, score: float) -> Severity:
        """
        Convert score to severity based on configured thresholds.

        Args:
            score: Anomaly score (0.0-1.0)

        Returns:
            Severity level
        """
        thresholds = {
            "critical": self.config.get("critical_threshold", 0.80),
            "high": self.config.get("high_threshold", 0.60),
            "medium": self.config.get("medium_threshold", 0.40),
        }

        if score >= thresholds["critical"]:
            return Severity.CRITICAL
        elif score >= thresholds["high"]:
            return Severity.HIGH
        elif score >= thresholds["medium"]:
            return Severity.MEDIUM
        else:
            return Severity.LOW


class RelativeDeviationDetector(AnomalyDetectionStrategy):
    """
    Relative and absolute deviation anomaly detector (default).

    Uses both absolute difference and relative deviation to identify
    anomalies. Requires both conditions to be met:
    - Absolute difference >= min_absolute_difference
    - Relative deviation >= min_relative_deviation

    **Formula:**
    ```
    absolute_difference = |observed - expected|
    relative_deviation = absolute_difference / max(|observed|, |expected|, 1)

    Score = relative_deviation (0.0-1.0)
    ```

    **Advantages:**
    - Simple, deterministic
    - No assumptions about distribution
    - Works with any value range
    - Handles edge cases (expected=0)

    **Disadvantages:**
    - Fixed thresholds may not adapt
    - Treats all stations equally
    - Ignores historical variability
    - No seasonal adjustment
    """

    def can_detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> bool:
        """Can always detect with this strategy (needs only 2 values)."""
        return True

    def detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> DetectionResult:
        """
        Detect anomaly using relative and absolute deviation.

        **Example:**
        ```
        observed = 20, expected = 10
        absolute_difference = |20 - 10| = 10
        relative_deviation = 10 / max(20, 10, 1) = 10/20 = 0.5

        If min_absolute_difference=3 and min_relative_deviation=0.25:
        - 10 >= 3 ✓
        - 0.5 >= 0.25 ✓
        → ANOMALY DETECTED with score 0.5
        ```
        """
        min_abs_diff = self.config.get("min_absolute_difference", 3.0)
        min_rel_dev = self.config.get("min_relative_deviation", 0.25)

        absolute_difference = abs(observed - expected)
        relative_deviation = absolute_difference / max(abs(observed), abs(expected), 1.0)
        score = relative_deviation

        # Check qualification
        is_anomaly = (
            absolute_difference >= min_abs_diff and
            relative_deviation >= min_rel_dev
        )

        if is_anomaly and context:
            dimension = "pickups"  # This would be passed separately in real code
            anomaly_type = self._classify_anomaly(observed, expected, dimension)
            severity = self._calculate_severity(score)
        else:
            anomaly_type = None
            severity = None

        explanation = (
            f"Deviation: observed={observed:.1f}, expected={expected:.1f}, "
            f"difference={absolute_difference:.1f}, relative={relative_deviation:.2f}"
        )

        return DetectionResult(
            detected=is_anomaly,
            anomaly_type=anomaly_type,
            severity=severity,
            score=score,
            absolute_difference=absolute_difference,
            relative_deviation=relative_deviation,
            explanation=explanation,
            evidence={
                "observed": observed,
                "expected": expected,
                "absolute_difference": absolute_difference,
                "relative_deviation": relative_deviation,
                "min_absolute_difference_threshold": min_abs_diff,
                "min_relative_deviation_threshold": min_rel_dev,
            },
            algorithm=self.name,
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "relative_deviation",
            "min_absolute_difference": self.config.get("min_absolute_difference", 3.0),
            "min_relative_deviation": self.config.get("min_relative_deviation", 0.25),
            "description": "Relative and absolute deviation anomaly detection",
        }


class ZScoreDetector(AnomalyDetectionStrategy):
    """
    Z-Score anomaly detector.

    Identifies anomalies based on statistical deviation from mean.

    **Formula:**
    ```
    z_score = (observed - mean(historical)) / std_dev(historical)

    Anomaly if |z_score| >= threshold (default: 2.5)
    ```

    **Advantages:**
    - Statistical foundation
    - Adapts to historical variability
    - Standard statistical interpretation
    - Handles scale differences

    **Disadvantages:**
    - Requires sufficient historical data (10+)
    - Sensitive to outliers in history
    - Assumes normal distribution
    - May miss anomalies in small datasets
    """

    def can_detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> bool:
        """Need at least 10 historical values for meaningful std dev."""
        return historical_values is not None and len(historical_values) >= 10

    def detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> DetectionResult:
        """
        Detect anomaly using Z-score.

        **Example:**
        ```
        historical = [5, 6, 7, 8, 7, 6, 8]
        mean = 6.71, std_dev = 1.0
        observed = 15

        z_score = (15 - 6.71) / 1.0 = 8.29

        If threshold = 2.5:
        8.29 >= 2.5 → ANOMALY DETECTED, score = min(1.0, 8.29/10) = 0.83
        ```
        """
        if not historical_values or len(historical_values) < 10:
            return DetectionResult(
                detected=False,
                anomaly_type=None,
                severity=None,
                score=0.0,
                absolute_difference=0.0,
                relative_deviation=0.0,
                explanation="Insufficient historical data for Z-score",
                evidence={},
                algorithm=self.name,
            )

        # Calculate statistics
        mean = sum(historical_values) / len(historical_values)
        variance = sum((x - mean) ** 2 for x in historical_values) / len(historical_values)
        std_dev = math.sqrt(variance)

        # Calculate Z-score
        if std_dev == 0:
            z_score = 0
        else:
            z_score = (observed - mean) / std_dev

        threshold = self.config.get("z_score_threshold", 2.5)
        is_anomaly = abs(z_score) >= threshold

        # Normalize score to 0.0-1.0
        score = min(1.0, abs(z_score) / 5.0)  # Normalize

        if is_anomaly:
            severity = self._calculate_severity(score)
        else:
            severity = None

        explanation = (
            f"Z-score: observed={observed:.1f}, mean={mean:.1f}, "
            f"std_dev={std_dev:.2f}, z_score={z_score:.2f}"
        )

        return DetectionResult(
            detected=is_anomaly,
            anomaly_type=None,  # Would be set by caller
            severity=severity,
            score=score,
            absolute_difference=abs(observed - mean),
            relative_deviation=score,
            explanation=explanation,
            evidence={
                "observed": observed,
                "mean": mean,
                "std_dev": std_dev,
                "z_score": z_score,
                "threshold": threshold,
                "sample_count": len(historical_values),
            },
            algorithm=self.name,
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "z_score",
            "z_score_threshold": self.config.get("z_score_threshold", 2.5),
            "description": "Statistical Z-score based anomaly detection",
        }


class MADDetector(AnomalyDetectionStrategy):
    """
    Modified Z-Score using Median Absolute Deviation (MAD).

    More robust to outliers than standard Z-score.

    **Formula:**
    ```
    median_value = median(historical)
    MAD = median(|x - median|)
    modified_z = 0.6745 * (observed - median) / MAD

    Anomaly if |modified_z| >= threshold (default: 3.5)
    ```

    **Advantages:**
    - Robust to extreme outliers
    - Less sensitive to data distribution
    - Better for real-world messy data
    - Statistical foundation

    **Disadvantages:**
    - Requires sufficient historical data
    - More computation than Z-score
    - Different thresholds than Z-score
    """

    def can_detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> bool:
        """Need at least 10 values for meaningful MAD."""
        return historical_values is not None and len(historical_values) >= 10

    def detect(
        self,
        observed: float,
        expected: float,
        historical_values: Optional[List[float]] = None,
        context: Optional[AnomalyContext] = None,
    ) -> DetectionResult:
        """
        Detect anomaly using Modified Z-Score (MAD).

        **Example:**
        ```
        historical = [5, 6, 7, 8, 7, 100]  # 100 is outlier
        median = 7
        deviations = [2, 1, 0, 1, 0, 93]
        MAD = median([0, 0, 1, 1, 2, 93]) = 1
        observed = 15

        modified_z = 0.6745 * (15 - 7) / 1 = 5.4

        If threshold = 3.5:
        5.4 >= 3.5 → ANOMALY DETECTED

        Note: 100 is not flagged as anomaly (robust!)
        ```
        """
        if not historical_values or len(historical_values) < 10:
            return DetectionResult(
                detected=False,
                anomaly_type=None,
                severity=None,
                score=0.0,
                absolute_difference=0.0,
                relative_deviation=0.0,
                explanation="Insufficient historical data for MAD",
                evidence={},
                algorithm=self.name,
            )

        # Calculate median
        sorted_values = sorted(historical_values)
        n = len(sorted_values)
        median = (
            sorted_values[n // 2]
            if n % 2 == 1
            else (sorted_values[n // 2 - 1] + sorted_values[n // 2]) / 2
        )

        # Calculate MAD
        deviations = [abs(x - median) for x in historical_values]
        sorted_deviations = sorted(deviations)
        m = len(sorted_deviations)
        mad = (
            sorted_deviations[m // 2]
            if m % 2 == 1
            else (sorted_deviations[m // 2 - 1] + sorted_deviations[m // 2]) / 2
        )

        # Calculate modified Z-score
        if mad == 0:
            modified_z = 0
        else:
            modified_z = 0.6745 * (observed - median) / mad

        threshold = self.config.get("mad_threshold", 3.5)
        is_anomaly = abs(modified_z) >= threshold

        score = min(1.0, abs(modified_z) / 7.0)  # Normalize

        if is_anomaly:
            severity = self._calculate_severity(score)
        else:
            severity = None

        explanation = (
            f"MAD: observed={observed:.1f}, median={median:.1f}, "
            f"MAD={mad:.2f}, modified_z={modified_z:.2f}"
        )

        return DetectionResult(
            detected=is_anomaly,
            anomaly_type=None,
            severity=severity,
            score=score,
            absolute_difference=abs(observed - median),
            relative_deviation=score,
            explanation=explanation,
            evidence={
                "observed": observed,
                "median": median,
                "mad": mad,
                "modified_z": modified_z,
                "threshold": threshold,
                "sample_count": len(historical_values),
            },
            algorithm=self.name,
        )

    def get_metadata(self) -> Dict[str, Any]:
        return {
            "algorithm": "mad",
            "mad_threshold": self.config.get("mad_threshold", 3.5),
            "description": "Median Absolute Deviation anomaly detection (robust)",
        }


def get_detector(
    algorithm_name: str,
    config: Dict[str, Any],
) -> AnomalyDetectionStrategy:
    """
    Factory function to get an anomaly detector instance.

    Args:
        algorithm_name: One of "relative_deviation", "z_score", "mad"
        config: Algorithm-specific configuration dictionary

    Returns:
        AnomalyDetectionStrategy instance

    Raises:
        ValueError: If algorithm name not recognized

    Example:
        >>> config = {"z_score_threshold": 2.5}
        >>> detector = get_detector("z_score", config)
        >>> result = detector.detect(observed=20, expected=10)
    """
    detectors = {
        "relative_deviation": RelativeDeviationDetector,
        "z_score": ZScoreDetector,
        "mad": MADDetector,
    }

    if algorithm_name not in detectors:
        raise ValueError(
            f"Unknown anomaly detection algorithm: {algorithm_name}. "
            f"Available: {', '.join(detectors.keys())}"
        )

    return detectors[algorithm_name](config)
