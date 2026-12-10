"""
BikeFlow Configuration Management System

Loads and validates configuration from environment variables and JSON files.
Provides centralized access to all configurable parameters throughout the system.

Configuration hierarchy (highest priority first):
1. Environment variables
2. .env file (via python-dotenv)
3. config/defaults.json
4. Hardcoded defaults in ConfigManager

All configuration is validated on initialization. Invalid values raise
ConfigurationError before any application code runs.
"""

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional, Type, TypeVar
from dotenv import load_dotenv

T = TypeVar('T')


class ConfigurationError(Exception):
    """Raised when configuration is invalid or missing."""
    pass


@dataclass
class DemandConfig:
    """Demand Analysis Agent configuration."""
    forecasting_algorithm: str = "historical_mean"
    min_baseline_samples: int = 3
    rolling_window_days: int = 7
    ewma_alpha: float = 0.2
    time_zone: str = "America/New_York"

    def validate(self) -> None:
        """Validate demand configuration parameters."""
        if self.forecasting_algorithm not in [
            "historical_mean", "rolling_average", "ewma", "seasonal", "auto"
        ]:
            raise ConfigurationError(
                f"Unknown forecasting_algorithm: {self.forecasting_algorithm}"
            )
        if self.min_baseline_samples < 2:
            raise ConfigurationError(
                "min_baseline_samples must be at least 2"
            )
        if self.rolling_window_days < 1:
            raise ConfigurationError(
                "rolling_window_days must be at least 1"
            )
        if not 0.0 <= self.ewma_alpha <= 1.0:
            raise ConfigurationError(
                "ewma_alpha must be between 0.0 and 1.0"
            )


@dataclass
class AnomalyConfig:
    """Anomaly Detection Agent configuration."""
    anomaly_algorithm: str = "relative_deviation"
    min_absolute_difference: float = 3.0
    min_relative_deviation: float = 0.25
    medium_threshold: float = 0.40
    high_threshold: float = 0.60
    critical_threshold: float = 0.80
    time_zone: str = "America/New_York"
    enable_deduplication: bool = True
    anomaly_expiration_days: int = 30

    def validate(self) -> None:
        """Validate anomaly configuration parameters."""
        if self.anomaly_algorithm not in [
            "relative_deviation", "z_score", "mad", "dynamic"
        ]:
            raise ConfigurationError(
                f"Unknown anomaly_algorithm: {self.anomaly_algorithm}"
            )
        if self.min_absolute_difference < 0:
            raise ConfigurationError(
                "min_absolute_difference cannot be negative"
            )
        if not 0 <= self.min_relative_deviation <= 1:
            raise ConfigurationError(
                "min_relative_deviation must be between 0 and 1"
            )
        if not (self.medium_threshold <= self.high_threshold <=
                self.critical_threshold <= 1):
            raise ConfigurationError(
                "Severity thresholds must satisfy: "
                "medium <= high <= critical <= 1"
            )


@dataclass
class RecommendationConfig:
    """Recommendation Agent configuration."""
    recommendation_strategy: str = "priority_weighted"
    max_distance_km: float = 2.0
    min_snapshot_stations: int = 10
    min_flow_pressure: float = 2.0
    max_bikes_per_recommendation: int = 10
    max_recommendations: int = 50
    min_bikes_to_move: int = 2
    time_zone: str = "America/New_York"
    enable_live_status: bool = False
    enable_nearby_alternatives: bool = False

    def validate(self) -> None:
        """Validate recommendation configuration parameters."""
        if self.recommendation_strategy not in [
            "nearest_surplus", "priority_weighted", "auto"
        ]:
            raise ConfigurationError(
                f"Unknown recommendation_strategy: "
                f"{self.recommendation_strategy}"
            )
        if self.max_distance_km <= 0:
            raise ConfigurationError("max_distance_km must be positive")
        if self.min_snapshot_stations < 2:
            raise ConfigurationError("min_snapshot_stations must be >= 2")


@dataclass
class DatabaseConfig:
    """PostgreSQL database configuration."""
    host: str = "127.0.0.1"
    port: int = 5433
    database: str = "bikeflow"
    user: str = "postgres"
    password: str = ""
    connect_timeout: int = 10

    def validate(self) -> None:
        """Validate database configuration."""
        if self.port < 1 or self.port > 65535:
            raise ConfigurationError(
                f"Database port must be 1-65535, got {self.port}"
            )
        if self.connect_timeout < 1:
            raise ConfigurationError("connect_timeout must be >= 1")


@dataclass
class KafkaConfig:
    """Apache Kafka configuration."""
    bootstrap_servers: str = "localhost:29092"
    request_topic: str = "bikeflow.pipeline.requests"
    event_topic: str = "bikeflow.agent.events"
    coordinator_group: str = "bikeflow-langgraph-coordinator"
    request_timeout_ms: int = 15000
    enable_idempotence: bool = True
    acks: str = "all"

    def validate(self) -> None:
        """Validate Kafka configuration."""
        if not self.bootstrap_servers:
            raise ConfigurationError("bootstrap_servers cannot be empty")
        if self.request_timeout_ms < 1000:
            raise ConfigurationError("request_timeout_ms must be >= 1000")
        if self.acks not in ["all", "0", "1"]:
            raise ConfigurationError(
                f"acks must be 'all', '0', or '1', got {self.acks}"
            )


@dataclass
class ApplicationConfig:
    """Global application configuration."""
    app_env: str = "development"
    log_level: str = "INFO"
    operating_mode: str = "historical"  # or "real-time"
    timezone: str = "America/New_York"

    def validate(self) -> None:
        """Validate application configuration."""
        if self.app_env not in ["development", "staging", "production"]:
            raise ConfigurationError(
                f"app_env must be development/staging/production, "
                f"got {self.app_env}"
            )
        if self.log_level not in [
            "DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"
        ]:
            raise ConfigurationError(
                f"log_level must be DEBUG/INFO/WARNING/ERROR/CRITICAL, "
                f"got {self.log_level}"
            )
        if self.operating_mode not in ["historical", "real-time"]:
            raise ConfigurationError(
                f"operating_mode must be historical or real-time, "
                f"got {self.operating_mode}"
            )


class ConfigManager:
    """
    Centralized configuration manager for BikeFlow.

    Loads configuration from multiple sources and provides validated
    access to all application settings.

    Usage:
        config = ConfigManager.load()
        print(config.demand.forecasting_algorithm)
        print(config.database.host)
    """

    def __init__(self):
        self.demand = DemandConfig()
        self.anomaly = AnomalyConfig()
        self.recommendation = RecommendationConfig()
        self.database = DatabaseConfig()
        self.kafka = KafkaConfig()
        self.app = ApplicationConfig()

    @classmethod
    def load(cls) -> 'ConfigManager':
        """
        Load configuration from environment and JSON files.

        Returns:
            ConfigManager: Fully initialized and validated configuration

        Raises:
            ConfigurationError: If any configuration is invalid
        """
        # Load .env file
        root_dir = Path(__file__).resolve().parent.parent
        env_file = root_dir / ".env"
        load_dotenv(env_file, override=True)

        # Load JSON defaults
        defaults_file = Path(__file__).resolve().parent / "defaults.json"
        defaults = {}
        if defaults_file.exists():
            with open(defaults_file) as f:
                defaults = json.load(f)

        # Create manager and populate from sources
        manager = cls()

        # Load environment-specific overrides
        manager._load_from_env()
        manager._load_from_json(defaults)

        # Validate all configurations
        manager._validate_all()

        return manager

    def _load_from_env(self) -> None:
        """Load configuration from environment variables."""
        # Application settings
        self.app.app_env = os.getenv("APP_ENV", self.app.app_env)
        self.app.log_level = os.getenv("LOG_LEVEL", self.app.log_level)
        self.app.operating_mode = os.getenv(
            "OPERATING_MODE", self.app.operating_mode
        )

        # Database settings
        self.database.host = os.getenv(
            "POSTGRES_HOST", self.database.host
        )
        try:
            self.database.port = int(
                os.getenv("POSTGRES_PORT", self.database.port)
            )
        except ValueError as e:
            raise ConfigurationError(f"POSTGRES_PORT must be an integer: {e}")

        self.database.database = os.getenv(
            "POSTGRES_DB", self.database.database
        )
        self.database.user = os.getenv(
            "POSTGRES_USER", self.database.user
        )
        self.database.password = os.getenv(
            "POSTGRES_PASSWORD", self.database.password
        )

        # Kafka settings
        self.kafka.bootstrap_servers = os.getenv(
            "KAFKA_BOOTSTRAP_SERVERS", self.kafka.bootstrap_servers
        )
        self.kafka.request_topic = os.getenv(
            "KAFKA_REQUEST_TOPIC", self.kafka.request_topic
        )
        self.kafka.event_topic = os.getenv(
            "KAFKA_EVENT_TOPIC", self.kafka.event_topic
        )
        self.kafka.coordinator_group = os.getenv(
            "KAFKA_COORDINATOR_GROUP", self.kafka.coordinator_group
        )

        # Demand settings
        self.demand.forecasting_algorithm = os.getenv(
            "DEMAND_FORECASTING_ALGORITHM",
            self.demand.forecasting_algorithm
        )
        try:
            self.demand.min_baseline_samples = int(
                os.getenv("DEMAND_MIN_BASELINE_SAMPLES",
                         self.demand.min_baseline_samples)
            )
        except ValueError as e:
            raise ConfigurationError(f"DEMAND_MIN_BASELINE_SAMPLES must be an integer: {e}")

        try:
            self.demand.rolling_window_days = int(
                os.getenv("DEMAND_ROLLING_WINDOW_DAYS",
                         self.demand.rolling_window_days)
            )
        except ValueError as e:
            raise ConfigurationError(f"DEMAND_ROLLING_WINDOW_DAYS must be an integer: {e}")

        # Anomaly settings
        self.anomaly.anomaly_algorithm = os.getenv(
            "ANOMALY_ALGORITHM", self.anomaly.anomaly_algorithm
        )
        try:
            self.anomaly.min_absolute_difference = float(
                os.getenv("ANOMALY_MIN_ABSOLUTE_DIFFERENCE",
                         self.anomaly.min_absolute_difference)
            )
        except ValueError as e:
            raise ConfigurationError(f"ANOMALY_MIN_ABSOLUTE_DIFFERENCE must be a float: {e}")

        # Recommendation settings
        self.recommendation.recommendation_strategy = os.getenv(
            "RECOMMENDATION_STRATEGY", self.recommendation.recommendation_strategy
        )
        try:
            self.recommendation.max_distance_km = float(
                os.getenv("RECOMMENDATION_MAX_DISTANCE_KM",
                         self.recommendation.max_distance_km)
            )
        except ValueError as e:
            raise ConfigurationError(f"RECOMMENDATION_MAX_DISTANCE_KM must be a float: {e}")

        self.recommendation.enable_live_status = (
            os.getenv("RECOMMENDATION_ENABLE_LIVE_STATUS", "false")
            .lower() == "true"
        )

    def _load_from_json(self, defaults: dict[str, Any]) -> None:
        """Load configuration from JSON defaults dictionary."""
        # This is for future JSON config file support
        # Currently, we primarily use environment variables
        pass

    def _validate_all(self) -> None:
        """Validate all configuration sections."""
        try:
            self.demand.validate()
            self.anomaly.validate()
            self.recommendation.validate()
            self.database.validate()
            self.kafka.validate()
            self.app.validate()
        except ConfigurationError as e:
            raise ConfigurationError(f"Configuration validation failed: {e}")

    def to_dict(self) -> dict[str, Any]:
        """
        Export configuration as a dictionary for logging/debugging.

        Returns sensitive data masked. Use carefully.
        """
        return {
            "app": {
                "app_env": self.app.app_env,
                "log_level": self.app.log_level,
                "operating_mode": self.app.operating_mode,
            },
            "database": {
                "host": self.database.host,
                "port": self.database.port,
                "database": self.database.database,
                "user": self.database.user,
                "password": "***MASKED***",
            },
            "kafka": {
                "bootstrap_servers": self.kafka.bootstrap_servers,
                "request_topic": self.kafka.request_topic,
                "event_topic": self.kafka.event_topic,
            },
            "demand": {
                "algorithm": self.demand.forecasting_algorithm,
                "min_samples": self.demand.min_baseline_samples,
            },
            "anomaly": {
                "algorithm": self.anomaly.anomaly_algorithm,
            },
            "recommendation": {
                "strategy": self.recommendation.recommendation_strategy,
                "max_distance_km": self.recommendation.max_distance_km,
            },
        }