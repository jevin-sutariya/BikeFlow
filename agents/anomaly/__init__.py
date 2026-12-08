"""
BikeFlow Anomaly Detection Agent Module

Provides anomaly detection with pluggable strategies and lifecycle management.

Strategies:
- relative_deviation: Default, uses absolute and relative deviation
- z_score: Statistical Z-score based detection
- mad: Median Absolute Deviation (robust to outliers)

Lifecycle:
- NEW: Newly detected
- ACTIVE: Persistent over multiple observations
- ESCALATED: High/critical severity
- RESOLVED: Addressed
- EXPIRED: Too old

Usage:
    from agents.anomaly import get_detector, AnomalyLifecycleManager

    # Detect
    detector = get_detector("relative_deviation", config)
    result = detector.detect(observed=20, expected=10)

    # Manage lifecycle
    manager = AnomalyLifecycleManager(conn, config)
    lifecycle = manager.get_or_create_lifecycle(metric_id, anomaly_type)
    if result.detected:
        manager.update_on_detection(lifecycle, result.severity.value)
"""

from agents.anomaly.strategies import (
    AnomalyDetectionStrategy,
    AnomalyType,
    Severity,
    AnomalyContext,
    DetectionResult,
    get_detector,
    RelativeDeviationDetector,
    ZScoreDetector,
    MADDetector,
)

from agents.anomaly.lifecycle import (
    AnomalyLifecycleManager,
    AnomalyLifecycle,
    AnomalyStatus,
)

__all__ = [
    "AnomalyDetectionStrategy",
    "AnomalyType",
    "Severity",
    "AnomalyContext",
    "DetectionResult",
    "get_detector",
    "RelativeDeviationDetector",
    "ZScoreDetector",
    "MADDetector",
    "AnomalyLifecycleManager",
    "AnomalyLifecycle",
    "AnomalyStatus",
]
