"""
BikeFlow Validation Utilities

Provides common validation functions for data, configuration, and parameters.

Usage:
    from utils.validators import (
        validate_station_id,
        validate_coordinates,
        validate_hour
    )

    validate_coordinates(40.7580, -73.9855)  # Raises ValueError if invalid
"""

from typing import Any, Callable, Optional, TypeVar, Union


T = TypeVar('T')


class ValidationError(ValueError):
    """Raised when validation fails."""
    pass


def validate_station_id(station_id: Any) -> str:
    """
    Validate a Citi Bike station ID.

    Station IDs are non-empty strings from the official data feed.

    Args:
        station_id: Value to validate

    Returns:
        str: The validated station ID

    Raises:
        ValidationError: If station ID is invalid

    Example:
        >>> validate_station_id("123")
        '123'
        >>> validate_station_id(123)
        '123'
        >>> validate_station_id("")
        ValidationError: station_id cannot be empty
    """
    if station_id is None:
        raise ValidationError("station_id cannot be None")

    station_id_str = str(station_id).strip()
    if not station_id_str:
        raise ValidationError("station_id cannot be empty")

    return station_id_str


def validate_coordinates(
    latitude: float,
    longitude: float,
) -> tuple[float, float]:
    """
    Validate geographic coordinates.

    Coordinates must be valid lat/lon values, typically within NYC area
    but accepted anywhere on Earth.

    Args:
        latitude: Latitude value (-90 to 90)
        longitude: Longitude value (-180 to 180)

    Returns:
        tuple: (latitude, longitude) validated

    Raises:
        ValidationError: If coordinates are invalid

    Example:
        >>> validate_coordinates(40.7580, -73.9855)  # NYC
        (40.7580, -73.9855)
        >>> validate_coordinates(91, 0)
        ValidationError: latitude must be between -90 and 90
    """
    try:
        lat = float(latitude)
        lon = float(longitude)
    except (TypeError, ValueError):
        raise ValidationError(
            f"coordinates must be numeric, got lat={latitude}, lon={longitude}"
        )

    if not -90 <= lat <= 90:
        raise ValidationError(
            f"latitude must be between -90 and 90, got {lat}"
        )
    if not -180 <= lon <= 180:
        raise ValidationError(
            f"longitude must be between -180 and 180, got {lon}"
        )

    return lat, lon


def validate_hour(hour: Any) -> int:
    """
    Validate a 24-hour clock hour (0-23).

    Args:
        hour: Value to validate (should be 0-23)

    Returns:
        int: The validated hour

    Raises:
        ValidationError: If hour is outside range

    Example:
        >>> validate_hour(14)
        14
        >>> validate_hour("9")
        9
        >>> validate_hour(25)
        ValidationError: hour must be between 0 and 23
    """
    try:
        hour_int = int(hour)
    except (TypeError, ValueError):
        raise ValidationError(f"hour must be numeric, got {hour}")

    if not 0 <= hour_int <= 23:
        raise ValidationError(
            f"hour must be between 0 and 23, got {hour_int}"
        )

    return hour_int


def validate_day_of_week(day: Any) -> int:
    """
    Validate day of week (0=Sunday to 6=Saturday, following PostgreSQL convention).

    Args:
        day: Value to validate (should be 0-6)

    Returns:
        int: The validated day

    Raises:
        ValidationError: If day is outside range

    Example:
        >>> validate_day_of_week(0)  # Sunday
        0
        >>> validate_day_of_week(5)  # Friday
        5
    """
    try:
        day_int = int(day)
    except (TypeError, ValueError):
        raise ValidationError(f"day_of_week must be numeric, got {day}")

    if not 0 <= day_int <= 6:
        raise ValidationError(
            f"day_of_week must be between 0 (Sunday) and 6 (Saturday), "
            f"got {day_int}"
        )

    return day_int


def validate_positive(
    value: Union[int, float],
    name: str = "value",
) -> Union[int, float]:
    """
    Validate that a value is positive (> 0).

    Args:
        value: Numeric value to validate
        name: Field name for error messages

    Returns:
        The validated value

    Raises:
        ValidationError: If value is not positive

    Example:
        >>> validate_positive(10, "bike_count")
        10
        >>> validate_positive(0, "distance")
        ValidationError: distance must be positive
    """
    try:
        num_value = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be numeric, got {value}")

    if num_value <= 0:
        raise ValidationError(f"{name} must be positive, got {num_value}")

    return value


def validate_non_negative(
    value: Union[int, float],
    name: str = "value",
) -> Union[int, float]:
    """
    Validate that a value is non-negative (>= 0).

    Args:
        value: Numeric value to validate
        name: Field name for error messages

    Returns:
        The validated value

    Raises:
        ValidationError: If value is negative

    Example:
        >>> validate_non_negative(10, "bike_count")
        10
        >>> validate_non_negative(-1, "count")
        ValidationError: count must be non-negative
    """
    try:
        num_value = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be numeric, got {value}")

    if num_value < 0:
        raise ValidationError(
            f"{name} must be non-negative, got {num_value}"
        )

    return value


def validate_in_range(
    value: Union[int, float],
    min_val: Union[int, float],
    max_val: Union[int, float],
    name: str = "value",
) -> Union[int, float]:
    """
    Validate that a value is within a range [min_val, max_val].

    Args:
        value: Numeric value to validate
        min_val: Minimum allowed value (inclusive)
        max_val: Maximum allowed value (inclusive)
        name: Field name for error messages

    Returns:
        The validated value

    Raises:
        ValidationError: If value is outside range

    Example:
        >>> validate_in_range(0.5, 0.0, 1.0, "alpha")
        0.5
        >>> validate_in_range(1.5, 0.0, 1.0, "alpha")
        ValidationError: alpha must be between 0.0 and 1.0
    """
    try:
        num_value = float(value)
    except (TypeError, ValueError):
        raise ValidationError(f"{name} must be numeric, got {value}")

    if not min_val <= num_value <= max_val:
        raise ValidationError(
            f"{name} must be between {min_val} and {max_val}, "
            f"got {num_value}"
        )

    return value


def validate_choice(
    value: str,
    allowed: list[str],
    name: str = "value",
) -> str:
    """
    Validate that a value is one of allowed choices.

    Args:
        value: Value to validate
        allowed: List of allowed values
        name: Field name for error messages

    Returns:
        str: The validated value

    Raises:
        ValidationError: If value not in allowed list

    Example:
        >>> validate_choice("high", ["low", "medium", "high"])
        'high'
        >>> validate_choice("invalid", ["low", "medium"])
        ValidationError: invalid must be one of: low, medium
    """
    if value not in allowed:
        raise ValidationError(
            f"{name} must be one of: {', '.join(allowed)}, "
            f"got '{value}'"
        )
    return value
