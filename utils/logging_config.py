"""
BikeFlow Logging Configuration

Provides consistent logging setup across all services and components.

Usage:
    from utils.logging_config import get_logger

    logger = get_logger(__name__)
    logger.info("Pipeline started", extra={"pipeline_id": "demo-001"})
    logger.warning("Station status not found", extra={"station_id": "123"})
"""

import logging
import logging.handlers
import sys
from pathlib import Path
from typing import Optional


def get_logger(
    name: str,
    level: Optional[str] = None,
    log_file: Optional[str] = None,
) -> logging.Logger:
    """
    Get a configured logger instance.

    Configuration:
    - Console output to stderr (readable format)
    - Optional file output with rotation
    - Structured fields support via extra dict
    - Log level configurable per logger

    Args:
        name: Logger name, typically __name__ from calling module
        level: Optional log level (DEBUG, INFO, WARNING, ERROR, CRITICAL).
               If None, uses level from configuration.
        log_file: Optional path to log file. If provided, enables file logging
                 with daily rotation.

    Returns:
        logging.Logger: Configured logger instance

    Example:
        >>> logger = get_logger(__name__)
        >>> logger.info("Processing started", extra={"count": 1000})
        >>> logger = get_logger("demand_agent", level="DEBUG")
    """
    logger = logging.getLogger(name)

    # Avoid adding handlers multiple times
    if logger.handlers:
        return logger

    # Determine log level
    if level is None:
        try:
            from config import get_config
            level = get_config().app.log_level
        except Exception:
            level = "INFO"

    logger.setLevel(getattr(logging, level))

    # Console handler (always enabled)
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(getattr(logging, level))
    console_formatter = logging.Formatter(
        fmt=(
            "%(asctime)s | %(name)-20s | %(levelname)-8s | %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    logger.addHandler(console_handler)

    # File handler (optional, with rotation)
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

        file_handler = logging.handlers.RotatingFileHandler(
            filename=log_path,
            maxBytes=10 * 1024 * 1024,  # 10 MB
            backupCount=5,  # Keep 5 rotated files
        )
        file_handler.setLevel(getattr(logging, level))
        file_formatter = logging.Formatter(
            fmt=(
                "%(asctime)s | %(name)-20s | %(levelname)-8s | "
                "%(funcName)-20s | %(lineno)-4d | %(message)s"
            ),
            datefmt="%Y-%m-%d %H:%M:%S",
        )
        file_handler.setFormatter(file_formatter)
        logger.addHandler(file_handler)

    return logger


def configure_root_logger(level: Optional[str] = None) -> None:
    """
    Configure the root logger for all modules.

    Call once at application startup to ensure consistent logging
    across all imported modules.

    Args:
        level: Optional log level override. If None, uses config value.

    Example:
        >>> from utils.logging_config import configure_root_logger
        >>> configure_root_logger()
    """
    if level is None:
        try:
            from config import get_config
            level = get_config().app.log_level
        except Exception:
            level = "INFO"

    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level))

    # Remove existing handlers (avoid duplicates)
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    # Add console handler
    console_handler = logging.StreamHandler(sys.stderr)
    console_handler.setLevel(getattr(logging, level))
    console_formatter = logging.Formatter(
        fmt=(
            "%(asctime)s | %(name)-20s | %(levelname)-8s | %(message)s"
        ),
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    root_logger.addHandler(console_handler)
