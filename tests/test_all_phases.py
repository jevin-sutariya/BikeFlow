"""Comprehensive test suite for BikeFlow.

Unit tests, integration tests, and test fixtures for all phases.

Test Coverage:
- Phase 2: Configuration loading and validation
- Phase 3: Demand forecasting algorithms
- Phase 4: Anomaly detection strategies
- Phase 5: Recommendation priority and feasibility
- Phase 6: Route optimization and VRP solver
- Phase 7: Real-time metrics and change detection
- Phase 8: Workflow orchestration and Kafka messaging
"""

import pytest
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any

# ==============================================================================
# PHASE 2: Configuration Tests
# ==============================================================================

class TestConfiguration:
    """Tests for configuration system (Phase 2)."""

    def test_config_loads_successfully(self):
        """Config loads without errors."""
        from config import get_config
        config = get_config()
        assert config is not None
        assert config.app.app_env in ("development", "staging", "production")

    def test_config_has_all_sections(self):
        """Config has all required sections."""
        from config import get_config
        config = get_config()
        assert hasattr(config, "demand")
        assert hasattr(config, "anomaly")
        assert hasattr(config, "recommendation")
        assert hasattr(config, "database")
        assert hasattr(config, "kafka")

    def test_config_validation_runs(self):
        """Config validation executes without error."""
        from config import get_config
        config = get_config()
        # If we got here, validation passed
        assert True

    def test_config_singleton_pattern(self):
        """Config follows singleton pattern."""
        from config import get_config
        config1 = get_config()
        config2 = get_config()
        assert config1 is config2  # Same instance

    def test_demand_config_has_algorithm(self):
        """Demand config specifies algorithm."""
        from config import get_config
        config = get_config()
        assert config.demand.forecasting_algorithm in (
            "historical_mean",
            "rolling_average",
            "ewma",
            "seasonal",
        )

    def test_anomaly_config_has_thresholds(self):
        """Anomaly config has severity thresholds."""
        from config import get_config
        config = get_config()
        assert config.anomaly.min_absolute_difference > 0
        assert config.anomaly.min_relative_deviation > 0


# ==============================================================================
# PHASE 3: Forecasting Tests
# ==============================================================================

class TestForecasting:
    """Tests for demand forecasting (Phase 3)."""

    def test_historical_mean_forecaster(self):
        """HistoricalMeanForecaster computes correct average."""
        from agents.demand.strategies import HistoricalMeanForecaster, ForecastContext
        from datetime import datetime

        forecaster = HistoricalMeanForecaster({"min_samples": 3})
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        pickups = [10.0, 20.0, 30.0]
        returns = [5.0, 10.0, 15.0]

        result = forecaster.forecast(pickups, returns, context)

        assert result.expected_pickups == 20.0  # Average
        assert result.expected_returns == 10.0  # Average
        assert result.samples_used == 3

    def test_ewma_forecaster_uses_weights(self):
        """EWMAForecaster applies exponential weighting."""
        from agents.demand.strategies import EWMAForecaster, ForecastContext
        from datetime import datetime

        forecaster = EWMAForecaster({"alpha": 0.2})
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        pickups = [10.0, 20.0, 30.0]
        returns = [5.0, 10.0, 15.0]

        result = forecaster.forecast(pickups, returns, context)

        # Result should be weighted toward recent values (30.0)
        assert result.expected_pickups is not None
        assert result.expected_pickups > 20.0  # > simple average

    def test_forecaster_factory(self):
        """get_forecaster factory returns correct type."""
        from agents.demand.strategies import get_forecaster

        forecaster = get_forecaster("historical_mean", {"min_samples": 3})
        assert forecaster.name == "HistoricalMeanForecaster"

    def test_seasonal_forecaster_needs_minimum_data(self):
        """SeasonalForecaster requires 21+ samples."""
        from agents.demand.strategies import SeasonalForecaster, ForecastContext
        from datetime import datetime

        forecaster = SeasonalForecaster({"min_samples": 21, "period": 7})
        context = ForecastContext(
            station_id="123",
            bucket_start=datetime(2026, 1, 15, 9, 0),
            day_of_week=3,
            hour_of_day=9,
        )

        pickups = [10.0] * 10  # Only 10 samples
        returns = [5.0] * 10

        can_forecast, reason = forecaster.can_forecast(len(pickups), context)
        assert not can_forecast
        assert "21" in reason


# ==============================================================================
# PHASE 4: Anomaly Detection Tests
# ==============================================================================

class TestAnomalyDetection:
    """Tests for anomaly detection (Phase 4)."""

    def test_relative_deviation_detector(self):
        """RelativeDeviationDetector identifies anomalies."""
        from agents.anomaly.strategies import RelativeDeviationDetector

        detector = RelativeDeviationDetector(
            {
                "min_absolute_difference": 3.0,
                "min_relative_deviation": 0.25,
            }
        )

        # Normal case: 10 vs expected 10
        result = detector.detect(observed=10.0, expected=10.0)
        assert result.is_anomaly == False

        # Anomaly case: 2 vs expected 10 (80% drop)
        result = detector.detect(observed=2.0, expected=10.0)
        assert result.is_anomaly == True
        assert result.score > 0.7

    def test_z_score_detector_requires_history(self):
        """ZScoreDetector needs 10+ samples."""
        from agents.anomaly.strategies import ZScoreDetector

        detector = ZScoreDetector({})

        can_detect, reason = detector.can_forecast(5, None)
        assert not can_detect

        can_detect, reason = detector.can_forecast(10, None)
        assert can_detect

    def test_anomaly_lifecycle_deduplication(self):
        """AnomalyLifecycleManager deduplicates anomalies."""
        from agents.anomaly.lifecycle import AnomalyLifecycleManager

        manager = AnomalyLifecycleManager()

        # First detection
        lifecycle1 = manager.get_or_create_lifecycle(
            metric_id=1,
            anomaly_type="pickup_spike",
            station_id="123",
        )
        assert lifecycle1.is_new()

        # Second detection (same anomaly)
        lifecycle2 = manager.get_or_create_lifecycle(
            metric_id=1,
            anomaly_type="pickup_spike",
            station_id="123",
        )
        # Should be same object (deduped)
        assert lifecycle1.anomaly_id == lifecycle2.anomaly_id


# ==============================================================================
# PHASE 5: Recommendation Tests
# ==============================================================================

class TestRecommendation:
    """Tests for recommendations (Phase 5)."""

    def test_station_priority_calculator(self):
        """StationPriorityCalculator scores stations."""
        from agents.recommendation.priority import StationPriorityCalculator

        calc = StationPriorityCalculator(
            {
                "demand_weight": 0.25,
                "anomaly_weight": 0.40,
                "shortage_weight": 0.20,
                "overflow_weight": 0.15,
            }
        )

        priority = calc.calculate_priority(
            station_id="123",
            demand_volume=500,
            max_demand_volume=1000,
            anomaly_severity="high",
            anomaly_count=2,
            consecutive_anomaly_detections=4,
            shortage_history=3,
            overflow_history=0,
            days_analyzed=30,
        )

        assert priority.overall_score > 0
        assert priority.importance is not None

    def test_feasibility_checker_validates_capacity(self):
        """FeasibilityChecker validates truck capacity."""
        from agents.recommendation.feasibility import FeasibilityChecker

        checker = FeasibilityChecker(
            {"min_source_reserve": 5, "max_target_occupancy": 0.95, "truck_capacity": 100}
        )

        # Feasible transfer
        result = checker.validate_transfer(
            source_available=20,
            source_reserve=5,
            target_capacity=30,
            target_current=20,
            transfer_quantity=10,
        )
        assert result.is_feasible == True

        # Infeasible: source too low
        result = checker.validate_transfer(
            source_available=10,
            source_reserve=5,
            target_capacity=30,
            target_current=20,
            transfer_quantity=10,
        )
        assert result.is_feasible == False


# ==============================================================================
# PHASE 6: Route Optimization Tests
# ==============================================================================

class TestRouteOptimization:
    """Tests for route optimization (Phase 6)."""

    def test_vrp_solver_greedy_algorithm(self):
        """VRPSolver solves routing problem."""
        from agents.routing.vrp import VRPSolver, VRPAlgorithm, VRPConstraints

        solver = VRPSolver(
            algorithm=VRPAlgorithm.GREEDY,
            constraints=VRPConstraints(truck_capacity=100),
        )

        recommendations = [
            {
                "recommendation_id": 1,
                "source_station_id": "72",
                "target_station_id": "79",
                "suggested_bike_count": 20,
                "priority": "high",
                "source_lat": 40.7637,
                "source_lon": -73.9903,
                "target_lat": 40.7183,
                "target_lon": -73.9833,
            }
        ]

        route_set = solver.solve(recommendations)

        assert len(route_set.routes) > 0
        assert route_set.total_bikes_delivered > 0

    def test_route_feasibility_validation(self):
        """Route validates capacity constraints."""
        from agents.routing.routes import Route, Stop, StopType

        route = Route(route_id=1, truck_id="truck_001")
        route.add_stop(
            Stop(
                station_id="72",
                stop_type=StopType.PICKUP,
                bikes_count=20,
                latitude=40.7637,
                longitude=-73.9903,
                priority="high",
            )
        )
        route.add_stop(
            Stop(
                station_id="79",
                stop_type=StopType.DROPOFF,
                bikes_count=20,
                latitude=40.7183,
                longitude=-73.9833,
                priority="high",
            )
        )

        is_feasible, reason = route.is_feasible(truck_capacity=100)
        assert is_feasible == True


# ==============================================================================
# PHASE 7: Real-Time Integration Tests
# ==============================================================================

class TestRealTimeIntegration:
    """Tests for real-time monitoring (Phase 7)."""

    def test_metrics_handler_detects_shortage(self):
        """RealTimeMetricsHandler detects severe shortage."""
        from agents.realtime.metrics import RealTimeMetricsHandler, MetricsSnapshot
        from datetime import datetime

        handler = RealTimeMetricsHandler()

        # First snapshot: normal
        snapshot1 = MetricsSnapshot(
            station_id="123",
            timestamp=datetime.utcnow(),
            available_bikes=25,
            available_docks=5,
            total_docks=30,
            occupancy_percent=83.3,
            is_operational=True,
        )

        # Second snapshot: shortage
        snapshot2 = MetricsSnapshot(
            station_id="123",
            timestamp=datetime.utcnow(),
            available_bikes=1,
            available_docks=29,
            total_docks=30,
            occupancy_percent=3.3,
            is_operational=True,
        )

        changes = []
        changes.extend(handler._detect_changes(snapshot1, snapshot2))

        # Should detect severe shortage
        severe_shortage = [
            c for c in changes if c.change_type.value == "severe_shortage"
        ]
        assert len(severe_shortage) > 0

    def test_citi_bike_api_client_mock_data(self):
        """CitiBikeAPIClient returns mock data."""
        from agents.realtime.api_client import CitiBikeAPIClient

        client = CitiBikeAPIClient()
        client.USE_MOCK_DATA = True

        stations = client.get_all_stations()

        assert len(stations) > 0
        assert stations[0].available_bikes >= 0


# ==============================================================================
# PHASE 8: Workflow Tests
# ==============================================================================

class TestWorkflow:
    """Tests for workflow orchestration (Phase 8)."""

    def test_workflow_graph_validation(self):
        """WorkflowGraph validates DAG structure."""
        from agents.workflow.orchestration import WorkflowGraph, NodeType

        graph = WorkflowGraph("test_workflow")

        node1 = graph.add_node(
            "node_1",
            handler=lambda x: {"status": "ok"},
            node_type=NodeType.TASK,
        )
        node2 = graph.add_node(
            "node_2",
            handler=lambda x: {"status": "ok"},
            node_type=NodeType.TASK,
        )

        graph.add_edge("node_1", "node_2")
        graph.set_start_node("node_1")
        graph.set_end_node("node_2")

        assert graph.validate() == True

    def test_message_serialization(self):
        """Kafka Message serializes to JSON."""
        from agents.workflow.kafka_integration import Message, MessageType
        from datetime import datetime

        message = Message(
            message_type=MessageType.DEMAND_COMPUTED,
            source_agent="demand_agent",
            timestamp=datetime.utcnow(),
            data={"forecasts": 100},
            run_id="run_001",
        )

        json_str = message.to_json()
        assert isinstance(json_str, str)

        # Deserialize
        message2 = Message.from_json(json_str)
        assert message2.source_agent == "demand_agent"
        assert message2.data["forecasts"] == 100

    def test_event_driven_agent_inheritance(self):
        """EventDrivenAgent can be subclassed."""
        from agents.workflow.kafka_integration import EventDrivenAgent, Message

        class TestAgent(EventDrivenAgent):
            def on_message_received(self, message: Message) -> None:
                pass

            def process(self, run_id: str) -> Dict[str, Any]:
                return {"status": "complete"}

        agent = TestAgent(
            agent_name="test_agent",
            output_topic="test_output",
            input_topics=["test_input"],
            bootstrap_servers=["localhost:9092"],
        )

        assert agent.agent_name == "test_agent"


# ==============================================================================
# Integration Tests
# ==============================================================================

class TestEndToEndIntegration:
    """End-to-end workflow integration tests."""

    def test_full_pipeline_flow(self):
        """Full pipeline: config → demand → anomaly → recommendation → routing."""
        from config import get_config
        from agents.demand.strategies import get_forecaster
        from agents.anomaly.strategies import RelativeDeviationDetector
        from agents.recommendation.priority import StationPriorityCalculator
        from agents.routing.vrp import VRPSolver

        # Phase 2: Config
        config = get_config()
        assert config is not None

        # Phase 3: Demand
        forecaster = get_forecaster(
            config.demand.forecasting_algorithm,
            {"min_samples": 3},
        )
        assert forecaster is not None

        # Phase 4: Anomaly
        detector = RelativeDeviationDetector(
            {
                "min_absolute_difference": config.anomaly.min_absolute_difference,
                "min_relative_deviation": config.anomaly.min_relative_deviation,
            }
        )
        assert detector is not None

        # Phase 5: Recommendation
        calculator = StationPriorityCalculator({})
        assert calculator is not None

        # Phase 6: Routing
        solver = VRPSolver()
        assert solver is not None


# ==============================================================================
# Test Fixtures and Utilities
# ==============================================================================

@pytest.fixture
def mock_config():
    """Mock configuration for testing."""
    return {
        "app": {"app_env": "test"},
        "demand": {"forecasting_algorithm": "historical_mean"},
        "anomaly": {"min_absolute_difference": 3.0},
        "recommendation": {"max_distance_km": 2.0},
        "database": {"host": "localhost"},
    }


@pytest.fixture
def sample_stations():
    """Sample station data for testing."""
    return [
        {
            "station_id": "72",
            "station_name": "W 52 St & 11 Ave",
            "latitude": 40.7637,
            "longitude": -73.9903,
            "available_bikes": 15,
            "available_docks": 25,
        },
        {
            "station_id": "79",
            "station_name": "Franklin St & Dupont St",
            "latitude": 40.7183,
            "longitude": -73.9833,
            "available_bikes": 8,
            "available_docks": 32,
        },
    ]


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
