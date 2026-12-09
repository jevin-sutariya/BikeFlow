from datetime import datetime, timezone

from agents.realtime.api_client import CitiBikeAPIClient


def test_invalid_station_timestamp_uses_valid_feed_timestamp(monkeypatch):
    feed_timestamp = 1796849810
    status_feed = {
        "last_updated": feed_timestamp,
        "data": {
            "stations": [
                {
                    "station_id": "invalid",
                    "last_reported": 86400,
                    "is_installed": 0,
                    "is_renting": 0,
                    "is_returning": 0,
                },
                {
                    "station_id": "valid",
                    "last_reported": feed_timestamp - 60,
                    "is_installed": 1,
                    "is_renting": 1,
                    "is_returning": 1,
                },
            ]
        },
    }
    station_info = {
        "data": {
            "stations": [
                {"station_id": "invalid", "name": "Inactive", "lat": 40.7, "lon": -74.0},
                {"station_id": "valid", "name": "Active", "lat": 40.8, "lon": -73.9},
            ]
        }
    }
    client = CitiBikeAPIClient()
    monkeypatch.setattr(client, "_fetch_json", lambda _url: status_feed)
    monkeypatch.setattr(client, "_fetch_station_info", lambda: station_info)

    stations = client.get_all_stations()

    assert stations[0].last_updated == datetime.fromtimestamp(
        feed_timestamp, tz=timezone.utc
    )
    assert stations[1].last_updated == datetime.fromtimestamp(
        feed_timestamp - 60, tz=timezone.utc
    )
