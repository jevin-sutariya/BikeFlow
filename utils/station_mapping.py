"""Conservative mapping between historical and GBFS station identifiers."""

import re
import unicodedata
from collections import defaultdict
from typing import Any, Iterable, Mapping

from utils.geo import haversine_distance


def _normalized_name(value: Any) -> str:
    normalized = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return re.sub(r"[^a-z0-9]+", "", normalized)


def resolve_historical_station_ids(
    historical_stations: Iterable[Mapping[str, Any]],
    gbfs_stations: Iterable[Mapping[str, Any]],
    max_distance_km: float = 0.025,
) -> dict[str, str]:
    """Return only one-to-one exact-name matches within the coordinate threshold."""
    gbfs_by_name: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for station in gbfs_stations:
        key = _normalized_name(station.get("station_name"))
        if key:
            gbfs_by_name[key].append(station)

    candidates_by_historical: dict[str, list[str]] = defaultdict(list)
    candidates_by_gbfs: dict[str, list[str]] = defaultdict(list)

    for historical in historical_stations:
        historical_id = str(historical.get("station_id", ""))
        name_key = _normalized_name(historical.get("station_name"))
        latitude = historical.get("latitude")
        longitude = historical.get("longitude")
        if not historical_id or not name_key or latitude is None or longitude is None:
            continue

        for gbfs in gbfs_by_name.get(name_key, []):
            gbfs_id = str(gbfs.get("station_id", ""))
            gbfs_latitude = gbfs.get("latitude")
            gbfs_longitude = gbfs.get("longitude")
            if not gbfs_id or gbfs_latitude is None or gbfs_longitude is None:
                continue
            if not (
                -90 <= float(latitude) <= 90
                and -180 <= float(longitude) <= 180
                and -90 <= float(gbfs_latitude) <= 90
                and -180 <= float(gbfs_longitude) <= 180
            ):
                continue
            if haversine_distance(
                float(latitude),
                float(longitude),
                float(gbfs_latitude),
                float(gbfs_longitude),
            ) <= max_distance_km:
                candidates_by_historical[historical_id].append(gbfs_id)
                candidates_by_gbfs[gbfs_id].append(historical_id)

    resolved = {}
    for historical_id, gbfs_ids in candidates_by_historical.items():
        if len(gbfs_ids) != 1:
            continue
        gbfs_id = gbfs_ids[0]
        historical_ids = candidates_by_gbfs[gbfs_id]
        if len(historical_ids) == 1 and historical_ids[0] == historical_id:
            resolved[gbfs_id] = historical_id
    return resolved
