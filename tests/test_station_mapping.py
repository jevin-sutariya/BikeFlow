from utils.station_mapping import resolve_historical_station_ids


def test_maps_only_unique_exact_name_and_nearby_station():
    historical = [
        {
            "station_id": "historic-1",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.7551,
            "longitude": -73.9866,
        }
    ]
    gbfs = [
        {
            "station_id": "gbfs-1",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.755135,
            "longitude": -73.98658,
        }
    ]

    assert resolve_historical_station_ids(historical, gbfs) == {
        "gbfs-1": "historic-1"
    }


def test_does_not_guess_ambiguous_or_distant_stations():
    historical = [
        {
            "station_id": "historic-1",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.7551,
            "longitude": -73.9866,
        },
        {
            "station_id": "historic-2",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.7551,
            "longitude": -73.9866,
        },
    ]
    gbfs = [
        {
            "station_id": "gbfs-1",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.755135,
            "longitude": -73.98658,
        },
        {
            "station_id": "gbfs-2",
            "station_name": "Broadway & W 41 St",
            "latitude": 40.8,
            "longitude": -73.9,
        },
    ]

    assert resolve_historical_station_ids(historical, gbfs) == {}
