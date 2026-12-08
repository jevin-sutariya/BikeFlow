"""Real-Time Integration Agent (Phase 7).

Connects BikeFlow to live Citi Bike data for continuous monitoring
and dynamic optimization.

Main components:
- CitiBikeAPIClient: Fetches real-time station status
- RealTimeMetricsHandler: Detects significant changes
- ExecutionTracker: Monitors route execution progress
- RealTimeIntegrationAgent: Orchestrates everything

Usage:
    from agents.realtime import RealTimeIntegrationAgent

    agent = RealTimeIntegrationAgent(polling_interval_seconds=30)
    agent.start_polling()  # Runs in background

    # Later:
    status = agent.get_operational_status()
    print(f"Active routes: {status['active_routes']}")
    print(f"Critical stations: {status['critical_stations_count']}")

    agent.stop_polling()
"""

from agents.realtime.agent import RealTimeIntegrationAgent
from agents.realtime.api_client import CitiBikeAPIClient, StationStatus
from agents.realtime.metrics import (
    RealTimeMetricsHandler,
    MetricsSnapshot,
    StationMetricsHistory,
    DetectedChange,
    ChangeType,
)
from agents.realtime.execution_tracker import (
    ExecutionTracker,
    RouteExecution,
    StopExecution,
    RouteStatus,
    StopStatus,
)

__all__ = [
    "RealTimeIntegrationAgent",
    "CitiBikeAPIClient",
    "StationStatus",
    "RealTimeMetricsHandler",
    "MetricsSnapshot",
    "StationMetricsHistory",
    "DetectedChange",
    "ChangeType",
    "ExecutionTracker",
    "RouteExecution",
    "StopExecution",
    "RouteStatus",
    "StopStatus",
]
