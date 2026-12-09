"""Reusable Streamlit dashboard components."""

import html

import streamlit as st
import folium
from streamlit_folium import st_folium
import pandas as pd
from typing import List, Dict, Any, Optional
from datetime import datetime


def render_metric_card(label: str, value: Any, unit: str = "", color: str = "blue"):
    """Render a metric card."""
    colors = {
        "blue": "#1f77b4",
        "green": "#2ca02c",
        "red": "#d62728",
        "orange": "#ff7f0e",
        "gray": "#7f7f7f",
    }

    col1, col2 = st.columns([3, 1])
    with col1:
        st.metric(label, f"{value} {unit}".strip())
    with col2:
        st.markdown(f"<div style='color: {colors.get(color, color)}'></div>", unsafe_allow_html=True)


def render_status_badge(status: str) -> str:
    """Render a status badge with color."""
    status_colors = {
        "pending": "🟡",
        "active": "🟢",
        "completed": "✅",
        "failed": "❌",
        "cancelled": "⚫",
        "paused": "⏸️",
        # Anomalies
        "new": "🆕",
        "escalated": "⚠️",
        "resolved": "✅",
        "expired": "⏱️",
        # Recommendations
        "accepted": "✅",
        "rejected": "❌",
        # Operational
        "ok": "✅",
        "error": "❌",
        "healthy": "✅",
        "degraded": "⚠️",
        "unhealthy": "❌",
    }

    emoji = status_colors.get(status.lower(), "•")
    return f"{emoji} {status}"


def render_priority_badge(priority: str) -> str:
    """Render priority badge."""
    priority_colors = {
        "low": "🟢",
        "medium": "🟡",
        "high": "🔴",
        "critical": "🔴🔴",
    }

    emoji = priority_colors.get(priority.lower(), "•")
    return f"{emoji} {priority}"


def render_severity_badge(severity: str) -> str:
    """Render severity badge."""
    return render_priority_badge(severity)


def render_station_map(
    stations: List[Dict[str, Any]],
    center_lat: float = 40.7128,
    center_lon: float = -74.0060,
    zoom_start: int = 12,
    highlight_station_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Render interactive station map with Folium."""
    try:
        # Create map
        m = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=zoom_start,
            tiles="OpenStreetMap",
        )

        # Add stations
        for station in stations:
            station_id = station.get("station_id", "")
            station_name = station.get("station_name") or "Station name unavailable"
            lat = station.get("latitude")
            lon = station.get("longitude")
            if lat is None or lon is None:
                continue

            occupancy = station.get("occupancy_percent")
            if station.get("last_updated") is None:
                color = "gray"
            elif station.get("is_operational") is False:
                color = "red"
            elif occupancy is not None and occupancy < 20:
                color = "orange"
            elif occupancy is not None and occupancy > 80:
                color = "darkred"
            elif station_id == highlight_station_id:
                color = "blue"
            else:
                color = "green"

            escape = lambda value: html.escape(str(value))
            display = lambda value, suffix="": (
                "N/A" if value is None else f"{escape(value)}{suffix}"
            )
            updated = station.get("last_updated")
            popup_text = f"""
            <b>{escape(station_name)}</b><br>
            GBFS ID: {escape(station_id)}<br>
            Historical ID: {display(station.get("historical_station_id"))}<br>
            Coordinates: {lat:.5f}, {lon:.5f}<br>
            Capacity: {display(station.get("capacity"))}<br>
            Bikes: {display(station.get("available_bikes"))}<br>
            Docks: {display(station.get("available_docks"))}<br>
            Occupancy: {display(occupancy, "%")}<br>
            Status: {escape(station.get("status", "No live data"))}<br>
            Updated: {display(updated)}<br>
            Source: {escape(station.get("data_source", "Unknown"))}
            """

            folium.CircleMarker(
                location=[lat, lon],
                radius=8,
                popup=folium.Popup(popup_text, max_width=250),
                tooltip=f"{escape(station_name)} ({escape(station_id)})",
                color=color,
                fill=True,
                fillColor=color,
                fillOpacity=0.7,
                weight=2,
            ).add_to(m)

        # Render
        return st_folium(m, width=700, height=500)

    except Exception as e:
        st.error(f"Map error: {str(e)}")
        return None


def render_route_map(
    stops: List[Dict[str, Any]],
    center_lat: float = 40.7128,
    center_lon: float = -74.0060,
) -> Optional[Dict[str, Any]]:
    """Render route with stops on map."""
    try:
        # Create map
        m = folium.Map(
            location=[center_lat, center_lon],
            zoom_start=12,
            tiles="OpenStreetMap",
        )

        # Add stops in order
        coordinates = []

        for stop in stops:
            sequence = stop.get("sequence", 0)
            station_name = html.escape(
                str(stop.get("station_name") or "Station name unavailable")
            )
            lat = stop.get("latitude")
            lon = stop.get("longitude")
            stop_type = stop.get("stop_type", "")
            status = stop.get("status", "pending")

            if lat is None or lon is None:
                continue
            coordinates.append([lat, lon])

            # Color by stop type
            color = (
                "blue"
                if stop_type == "start"
                else "green"
                if stop_type == "dropoff"
                else "red"
            )

            # Marker icon
            icon = folium.Icon(color=color, icon="info-sign", prefix="glyphicon")

            popup_text = f"""
            <b>Stop {sequence}</b><br>
            {station_name}<br>
            Type: {stop_type}<br>
            Status: {render_status_badge(status)}
            """

            folium.Marker(
                location=[lat, lon],
                popup=folium.Popup(popup_text, max_width=250),
                icon=icon,
            ).add_to(m)

        # Draw route line
        if coordinates:
            folium.PolyLine(
                coordinates,
                color="blue",
                weight=2,
                opacity=0.7,
            ).add_to(m)

        # Render
        return st_folium(m, width=700, height=500)

    except Exception as e:
        st.error(f"Map error: {str(e)}")
        return None


def render_data_table(
    data: List[Dict[str, Any]],
    columns: Optional[List[str]] = None,
    key: Optional[str] = None,
) -> Optional[pd.DataFrame]:
    """Render data as table."""
    if not data:
        st.info("No data to display")
        return None

    try:
        df = pd.DataFrame(data)

        # Filter columns if specified
        if columns:
            df = df[[col for col in columns if col in df.columns]]

        # Format dates
        for col in df.columns:
            if "timestamp" in col.lower() or "date" in col.lower() or "at" in col.lower():
                try:
                    df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d %H:%M")
                except:
                    pass

        st.dataframe(df, use_container_width=True, key=key)
        return df

    except Exception as e:
        st.error(f"Table error: {str(e)}")
        return None


def render_summary_metrics(stats: Dict[str, Any]):
    """Render summary metrics in columns."""
    if not stats:
        return

    cols = st.columns(len(stats))

    for col, (label, value) in zip(cols, stats.items()):
        with col:
            st.metric(label, value)


def render_tabs(tab_names: List[str]) -> int:
    """Render tabs and return selected tab index."""
    tabs = st.tabs(tab_names)
    return list(tabs).index(st.session_state.get("selected_tab", tabs[0])) if tabs else 0


def render_sidebar_menu(menu_items: Dict[str, str]) -> Optional[str]:
    """Render sidebar navigation menu."""
    with st.sidebar:
        st.markdown("## Navigation")
        selected = st.radio("", options=list(menu_items.values()))
        return selected
