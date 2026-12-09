"""Real-time data integration for BikeFlow.

Fetches live station status from Citi Bike API and processes
continuous data streams for real-time anomaly detection and
dynamic route optimization.

No external API library dependencies - pure HTTP requests.
"""

import json
import time
from typing import Dict, List, Any, Optional
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
import urllib.request
import urllib.error

from utils import get_logger

logger = get_logger(__name__)

MIN_VALID_GBFS_TIMESTAMP = 946684800


def _parse_gbfs_timestamp(value: Any) -> Optional[datetime]:
    try:
        timestamp = int(value)
        if timestamp < MIN_VALID_GBFS_TIMESTAMP:
            return None
        return datetime.fromtimestamp(timestamp, tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return None


@dataclass
class StationStatus:
    """Real-time status of a single station."""
    station_id: str
    station_name: str
    latitude: float
    longitude: float
    available_bikes: int
    available_docks: int
    total_docks: int
    is_installed: bool
    is_renting: bool
    is_returning: bool
    last_updated: datetime

    @property
    def occupancy_percent(self) -> float:
        """Percentage of docks occupied."""
        if self.total_docks == 0:
            return 0.0
        return (self.total_docks - self.available_docks) / self.total_docks * 100

    @property
    def availability_percent(self) -> float:
        """Percentage of bikes available."""
        if self.total_docks == 0:
            return 0.0
        return self.available_bikes / self.total_docks * 100

    def to_dict(self) -> Dict[str, Any]:
        """Export as dictionary."""
        return {
            "station_id": self.station_id,
            "station_name": self.station_name,
            "coordinates": {"lat": self.latitude, "lon": self.longitude},
            "bikes": self.available_bikes,
            "docks": self.available_docks,
            "total_docks": self.total_docks,
            "occupancy_percent": round(self.occupancy_percent, 1),
            "availability_percent": round(self.availability_percent, 1),
            "is_operational": self.is_installed and self.is_renting and self.is_returning,
            "last_updated": self.last_updated.isoformat(),
        }


class CitiBikeAPIClient:
    """Client for Citi Bike real-time station data API.

    Citi Bike provides real-time station status via their free API:
    https://gbfs.citibikenyc.com/gbfs/en/station_status.json

    Data updates every ~10 seconds in production.
    """

    # Citi Bike GBFS API endpoints
    BASE_URL = "https://gbfs.citibikenyc.com/gbfs/en"
    STATION_STATUS_URL = f"{BASE_URL}/station_status.json"
    STATION_INFO_URL = f"{BASE_URL}/station_information.json"

    # Fallback to test data if API unavailable
    USE_MOCK_DATA = False

    def __init__(self, timeout_seconds: int = 10, max_retries: int = 3):
        """Initialize API client.

        Args:
            timeout_seconds: HTTP request timeout
            max_retries: Number of retries on failure
        """
        self.timeout_seconds = timeout_seconds
        self.max_retries = max_retries
        self._station_info_cache: Optional[Dict[str, Any]] = None
        self._cache_timestamp: Optional[datetime] = None
        self._cache_ttl_seconds = 3600  # Cache station info for 1 hour

    def _fetch_json(self, url: str) -> Optional[Dict[str, Any]]:
        """Fetch JSON from URL with retry logic.

        Args:
            url: URL to fetch

        Returns:
            Parsed JSON dict or None if failed
        """
        for attempt in range(self.max_retries):
            try:
                with urllib.request.urlopen(url, timeout=self.timeout_seconds) as response:
                    data = json.loads(response.read().decode())
                    logger.debug(f"Fetched data from {url}")
                    return data
            except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError) as e:
                logger.warning(
                    f"Failed to fetch {url} (attempt {attempt + 1}/{self.max_retries}): {e}"
                )
                if attempt < self.max_retries - 1:
                    time.sleep(1 + attempt)  # Exponential backoff
                continue

        logger.error(f"Failed to fetch {url} after {self.max_retries} attempts")
        return None

    def get_all_stations(self) -> List[StationStatus]:
        """Fetch real-time status of all stations.

        Returns:
            List of StationStatus objects
        """
        if self.USE_MOCK_DATA:
            return self._get_mock_stations()

        # Fetch current status
        status_data = self._fetch_json(self.STATION_STATUS_URL)
        if not status_data:
            logger.error("Could not fetch station status")
            return []
        feed_timestamp = _parse_gbfs_timestamp(status_data.get("last_updated"))
        if feed_timestamp is None:
            raise ValueError("GBFS station status feed has no last_updated timestamp")

        # Fetch station info (coordinates, name)
        info_data = self._fetch_station_info()
        if not info_data:
            logger.error("Could not fetch station info")
            return []

        # Build station map from info
        station_info_map = {
            station["station_id"]: station
            for station in info_data.get("data", {}).get("stations", [])
        }

        # Combine status and info
        stations = []
        for status in status_data.get("data", {}).get("stations", []):
            station_id = status["station_id"]
            info = station_info_map.get(station_id, {})

            if not info:
                logger.debug(f"No info found for station {station_id}, skipping")
                continue
            last_updated = (
                _parse_gbfs_timestamp(status.get("last_reported")) or feed_timestamp
            )

            stations.append(
                StationStatus(
                    station_id=station_id,
                    station_name=info.get("name", f"Station {station_id}"),
                    latitude=info.get("lat", 0.0),
                    longitude=info.get("lon", 0.0),
                    available_bikes=status.get("num_bikes_available", 0),
                    available_docks=status.get("num_docks_available", 0),
                    total_docks=status.get("capacity", 0),
                    is_installed=status.get("is_installed", False),
                    is_renting=status.get("is_renting", False),
                    is_returning=status.get("is_returning", False),
                    last_updated=last_updated,
                )
            )

        logger.info(f"Fetched status for {len(stations)} stations")
        return stations

    def _fetch_station_info(self) -> Optional[Dict[str, Any]]:
        """Fetch station information with caching.

        Returns:
            Station info data or None
        """
        # Return cached data if still valid
        if (
            self._station_info_cache
            and self._cache_timestamp
            and datetime.utcnow() - self._cache_timestamp < timedelta(seconds=self._cache_ttl_seconds)
        ):
            logger.debug("Using cached station info")
            return self._station_info_cache

        # Fetch fresh data
        data = self._fetch_json(self.STATION_INFO_URL)
        if data:
            self._station_info_cache = data
            self._cache_timestamp = datetime.utcnow()

        return data

    @staticmethod
    def _get_mock_stations() -> List[StationStatus]:
        """Return mock station data for testing.

        Used when API is unavailable or in testing scenarios.
        """
        mock_data = [
            {
                "station_id": "72",
                "station_name": "W 52 St & 11 Ave",
                "latitude": 40.7637,
                "longitude": -73.9903,
                "available_bikes": 15,
                "available_docks": 25,
                "total_docks": 40,
            },
            {
                "station_id": "79",
                "station_name": "Franklin St & Dupont St",
                "latitude": 40.7183,
                "longitude": -73.9833,
                "available_bikes": 8,
                "available_docks": 32,
                "total_docks": 40,
            },
            {
                "station_id": "82",
                "station_name": "St James Pl & Pearl St",
                "latitude": 40.7114,
                "longitude": -74.0007,
                "available_bikes": 32,
                "available_docks": 8,
                "total_docks": 40,
            },
        ]

        return [
            StationStatus(
                station_id=s["station_id"],
                station_name=s["station_name"],
                latitude=s["latitude"],
                longitude=s["longitude"],
                available_bikes=s["available_bikes"],
                available_docks=s["available_docks"],
                total_docks=s["total_docks"],
                is_installed=True,
                is_renting=True,
                is_returning=True,
                last_updated=datetime.utcnow(),
            )
            for s in mock_data
        ]

    def get_station_by_id(self, station_id: str) -> Optional[StationStatus]:
        """Get real-time status of a single station.

        Args:
            station_id: ID of station to fetch

        Returns:
            StationStatus or None if not found
        """
        stations = self.get_all_stations()
        for station in stations:
            if station.station_id == station_id:
                return station
        return None
