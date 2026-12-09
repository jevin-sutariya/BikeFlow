"""Public map and station directory views."""

import math

import pandas as pd
import streamlit as st

from dashboard.api_client import get_api_client
from dashboard.components import render_station_map


PAGE_SIZE = 250


def _load_page(search: str, status_filter: str, page_number: int):
    offset = (page_number - 1) * PAGE_SIZE
    with st.spinner("Loading station data..."):
        return get_api_client().get_station_catalog_page(
            limit=PAGE_SIZE,
            offset=offset,
            search=search or None,
            status_filter=status_filter,
        )


def _render_catalog(title: str, map_first: bool) -> None:
    st.title(title)
    st.caption(
        "Current station availability comes from Citi Bike GBFS. "
        "Missing live values are shown as N/A, never as zero."
    )

    controls, _ = st.columns([2, 1])
    with controls:
        search = st.text_input("Search station name or ID", key=f"{title}_search")
        status_labels = {
            "all": "All stations",
            "operational": "Operational",
            "offline": "Offline",
            "live": "Live data available",
            "no_live_data": "No live data",
        }
        status_filter = st.selectbox(
            "Station filter",
            options=list(status_labels),
            format_func=lambda value: status_labels[value],
            key=f"{title}_status_filter",
        )

    first_page = _load_page(search, status_filter, 1)
    if first_page is None:
        return
    total = first_page["total"]
    page_count = max(1, math.ceil(total / PAGE_SIZE))
    page_key = f"{title}_page"
    if st.session_state.get(page_key, 1) > page_count:
        st.session_state[page_key] = page_count
    page_number = st.number_input(
        "Page",
        min_value=1,
        max_value=page_count,
        value=1,
        step=1,
        key=page_key,
    )
    page = (
        first_page
        if page_number == 1
        else _load_page(search, status_filter, int(page_number))
    )
    if page is None:
        return

    stations = page["items"]
    if not stations:
        st.info("No stations match these search and filter settings.")
        return

    st.caption(
        f"Showing {len(stations)} of {total} stations on page "
        f"{int(page_number)} of {page_count}."
    )
    live_count = sum(station.get("last_updated") is not None for station in stations)
    st.caption(
        f"{live_count} of {len(stations)} stations on this page have live data."
    )

    station_labels = {
        station["station_id"]: (
            f"{station.get('station_name') or 'Station name unavailable'} "
            f"({station['station_id']})"
        )
        for station in stations
    }
    selected_id = st.selectbox(
        "Select a station for details",
        options=list(station_labels),
        format_func=lambda station_id: station_labels[station_id],
        key=f"{title}_selected_station",
    )
    selected = next(
        station for station in stations if station["station_id"] == selected_id
    )
    _render_station_details(selected)

    if map_first:
        render_station_map(
            stations,
            center_lat=selected["latitude"],
            center_lon=selected["longitude"],
            zoom_start=13,
            highlight_station_id=selected_id,
        )

    rows = []
    for station in stations:
        rows.append(
            {
                "Station Name": station.get("station_name") or "Name unavailable",
                "Station ID": station["station_id"],
                "Historical ID": station.get("historical_station_id") or "N/A",
                "Capacity": station.get("capacity")
                if station.get("capacity") is not None
                else "N/A",
                "Bikes": station.get("available_bikes")
                if station.get("available_bikes") is not None
                else "N/A",
                "Docks": station.get("available_docks")
                if station.get("available_docks") is not None
                else "N/A",
                "Occupancy": (
                    f"{station['occupancy_percent']:.1f}%"
                    if station.get("occupancy_percent") is not None
                    else "N/A"
                ),
                "Status": station.get("status", "No live data"),
                "Last Updated": station.get("last_updated") or "N/A",
            }
        )

    st.dataframe(
        pd.DataFrame(rows),
        use_container_width=True,
        hide_index=True,
    )
    if not map_first:
        render_station_map(
            stations,
            center_lat=selected["latitude"],
            center_lon=selected["longitude"],
            zoom_start=13,
            highlight_station_id=selected_id,
        )


def _render_station_details(station: dict) -> None:
    st.markdown(f"### {station.get('station_name') or 'Station name unavailable'}")
    st.caption(
        f"Station ID: `{station['station_id']}` | "
        f"Coordinates: {station['latitude']:.5f}, {station['longitude']:.5f}"
    )
    if station.get("historical_station_id"):
        st.caption(
            f"Historical dataset ID: `{station['historical_station_id']}` "
            f"(matched by {station.get('mapping_method')})"
        )
    columns = st.columns(4)
    values = [
        ("Capacity", station.get("capacity")),
        ("Available bikes", station.get("available_bikes")),
        ("Available docks", station.get("available_docks")),
        ("Occupancy", station.get("occupancy_percent")),
    ]
    for column, (label, value) in zip(columns, values):
        display = "N/A" if value is None else value
        if label == "Occupancy" and value is not None:
            display = f"{value:.1f}%"
        column.metric(label, display)

    updated = station.get("last_updated")
    if updated:
        st.caption(
            f"Status: **{station.get('status', 'Unknown')}** | "
            f"Last updated: {updated} | Source: {station.get('data_source', 'Unknown')}"
        )
    else:
        st.info(
            "Live station data is unavailable. Availability, occupancy, and "
            "operational status are not inferred from historical trip metrics."
        )


def render_public_map() -> None:
    _render_catalog("Public Map", map_first=True)


def render_stations() -> None:
    _render_catalog("Stations", map_first=False)
