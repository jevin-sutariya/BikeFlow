"""Public configuration access."""

from config.manager import ConfigManager


def get_config() -> ConfigManager:
    return ConfigManager.load()