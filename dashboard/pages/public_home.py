"""Public Station Search Dashboard (No Authentication Required)."""

import streamlit as st
import pandas as pd
from math import radians, cos, sin, asin, sqrt
from dashboard.api_client import get_api_client
from dashboard.components import (
    render_station_map,
    render_data_table,
)


def render():
    """Render public station search dashboard."""
    st.title("🚴 Find a Bike Station")
    st.markdown("**Search nearby Citi Bike stations in real-time**")

    client = get_api_client()

    # ========================================================================
    # Tabs
    # ========================================================================

    tab_search, tab_about = st.tabs(["Find Stations", "About"])

    # ========================================================================
    # Tab 1: Search
    # ========================================================================

    with tab_search:
        col1, col2 = st.columns([2, 1])

        with col2:
            st.markdown("### Location")

            use_current_location = st.checkbox("📍 Use my location", value=False)

            if not use_current_location:
                # Manual input
                latitude = st.number_input(
                    "Latitude",
                    min_value=-90.0,
                    max_value=90.0,
                    value=40.7128,
                    step=0.01,
                )
                longitude = st.number_input(
                    "Longitude",
                    min_value=-180.0,
                    max_value=180.0,
                    value=-74.0060,
                    step=0.01,
                )
            else:
                st.info("🔒 Enable location permission in your browser")
                latitude = 40.7128  # Default to NYC
                longitude = -74.0060

            st.markdown("### Search Settings")

            radius_km = st.slider(
                "Search Radius (km)",
                min_value=0.5,
                max_value=10.0,
                value=2.0,
                step=0.5,
            )

            search_type = st.radio(
                "Show:",
                ["All Stations", "Stations with Bikes", "Stations with Docks"],
            )

            limit = st.slider(
                "Max Results",
                min_value=5,
                max_value=50,
                value=20,
            )

            if st.button("🔍 Search", use_container_width=True):
                st.session_state.search_lat = latitude
                st.session_state.search_lon = longitude
                st.session_state.search_radius = radius_km
                st.session_state.search_type = search_type
                st.session_state.search_limit = limit

        with col1:
            st.markdown("### Results")

            # Perform search
            if "search_lat" in st.session_state:
                bikes_filter = search_type == "Stations with Bikes"
                docks_filter = search_type == "Stations with Docks"

                stations = client.get_nearby_stations(
                    latitude=st.session_state.search_lat,
                    longitude=st.session_state.search_lon,
                    radius_km=st.session_state.search_radius,
                    limit=st.session_state.search_limit,
                    bikes_available=bikes_filter,
                    docks_available=docks_filter,
                )

                if stations:
                    st.markdown(f"**Found {len(stations)} stations**")

                    # Map
                    render_station_map(
                        stations,
                        center_lat=st.session_state.search_lat,
                        center_lon=st.session_state.search_lon,
                    )

                    st.markdown("---")

                    # Results table
                    st.markdown("### Nearby Stations")

                    table_data = []
                    for station in stations:
                        occupancy = (
                            station.get("available_bikes", 0)
                            / (
                                station.get("available_bikes", 0)
                                + station.get("available_docks", 0)
                            )
                            * 100
                            if (
                                station.get("available_bikes", 0)
                                + station.get("available_docks", 0)
                            )
                            > 0
                            else 0
                        )

                        status_icon = "✅" if station.get("is_operational") else "❌"

                        table_data.append(
                            {
                                "Distance": f"{station['distance_km']:.2f} km",
                                "Station": station["station_name"],
                                "🚴 Bikes": station.get("available_bikes", 0),
                                "🔌 Docks": station.get("available_docks", 0),
                                "Occupancy": f"{occupancy:.0f}%",
                                "Status": status_icon,
                                "Updated": station["last_updated"][:19],
                            }
                        )

                    df = pd.DataFrame(table_data)
                    st.dataframe(df, use_container_width=True, hide_index=True)

                    st.markdown("---")
                    st.info("💡 Data updates every 10-30 seconds from Citi Bike GBFS feed")

                else:
                    st.warning("No stations found in that radius")
            else:
                st.info("👈 Use the sidebar to search for stations")

    # ========================================================================
    # Tab 2: About
    # ========================================================================

    with tab_about:
        st.markdown("""
        ## About BikeFlow

        BikeFlow is an intelligent bike-sharing optimization system that helps you find available
        bikes and docks across the Citi Bike network.

        ### Features
        - 🗺️ **Real-time Station Search** - Find nearby stations with current availability
        - 📊 **Live Data** - Updates from Citi Bike every 10-30 seconds
        - 🚗 **Optimized Routes** - Bike rebalancing to maintain network stability
        - 📈 **Smart Predictions** - Forecasted demand to prevent shortages

        ### How It Works
        1. Enter your location or allow location access
        2. Set search radius and preferences
        3. View nearby stations on the map
        4. Check real-time availability

        ### Technology
        - **Backend:** FastAPI with PostgreSQL
        - **Frontend:** Streamlit
        - **Data:** Citi Bike GBFS API
        - **Algorithms:** Machine learning for demand prediction

        ### Demo Credentials
        | Role | Username | Password |
        |------|----------|----------|
        | Admin | admin | admin123 |
        | Manager | manager | manager123 |
        | Driver 1 | driver1 | driver123 |
        | Driver 2 | driver2 | driver123 |

        > 👉 Log in with a demo account to access the management and driver dashboards
        """)
