"""
BikeFlow Configuration Module

Provides centralized access to all application configuration.

Usage:
    from config import get_config

    config = get_config()
    print(config.database.host)
    print(config.demand.forecasting_algorithm)
"""

from config.manager import ConfigManager, ConfigurationError

_config_instance = None


def get_config() -> ConfigManager:
    """
    Get the global configuration instance.

    Loads configuration on first call, then returns cached instance.
    This ensures configuration is loaded exactly once during application startup.

    Returns:
        ConfigManager: The loaded and validated configuration

    Raises:
        ConfigurationError: If configuration is invalid

    Example:
        >>> config = get_config()
        >>> config.demand.forecasting_algorithm
        'historical_mean'
    """
    global _config_instance
    if _config_instance is None:
        _config_instance = ConfigManager.load()
    return _config_instance


def reset_config() -> None:
    """Reset the cached configuration instance. Used primarily for testing."""
    global _config_instance
    _config_instance = None


__all__ = [
    "get_config",
    "reset_config",
    "ConfigManager",
    "ConfigurationError",
]
