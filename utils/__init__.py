"""
BikeFlow Shared Utilities

Provides common functions used across all services and components:
- Logging configuration and setup
- Validation functions for data, coordinates, parameters
- Common decorators for error handling and logging
- Database connection helpers

Usage:
    from utils.logging_config import get_logger
    from utils.validators import validate_coordinates, ValidationError

    logger = get_logger(__name__)
"""

from utils.logging_config import get_logger, configure_root_logger
from utils.validators import (
    ValidationError,
    validate_station_id,
    validate_coordinates,
    validate_hour,
    validate_day_of_week,
    validate_positive,
    validate_non_negative,
    validate_in_range,
    validate_choice,
)

__all__ = [
    "get_logger",
    "configure_root_logger",
    "ValidationError",
    "validate_station_id",
    "validate_coordinates",
    "validate_hour",
    "validate_day_of_week",
    "validate_positive",
    "validate_non_negative",
    "validate_in_range",
    "validate_choice",
]
