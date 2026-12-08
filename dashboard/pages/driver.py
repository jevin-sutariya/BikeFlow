"""Driver Route Execution Dashboard."""

import streamlit as st
import pandas as pd
from datetime import datetime
from dashboard.api_client import get_api_client
from dashboard.auth import get_current_user as get_auth_user
from dashboard.components import (
    render_metric_card,
    render_status_badge,
    render_data_table,
    render_route_map,
)


def render():
    """Render driver dashboard."""
    user = get_auth_user()
    client = get_api_client()

    st.title("🚗 Driver Dashboard")
    st.markdown(f"**Driver:** {user['full_name']}")

    # ========================================================================
    # Tabs
    # ========================================================================

    tab_home, tab_routes, tab_map, tab_history = st.tabs(
        [
            "Home",
            "My Routes",
            "Route Map",
            "History",
        ]
    )

    # ========================================================================
    # Tab 1: Home
    # ========================================================================

    with tab_home:
        st.markdown("## Driver Home")

        # Get active routes
        my_routes = client.get_my_routes() or []
        active_routes = [r for r in my_routes if r["status"] == "active"]
        completed_routes = [r for r in my_routes if r["status"] == "completed"]

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("Total Routes", len(my_routes))

        with col2:
            st.metric("Active Routes", len(active_routes))

        with col3:
            st.metric("Completed", len(completed_routes))

        with col4:
            if active_routes:
                active_route = active_routes[0]
                st.metric(
                    "Current Load",
                    f"{active_route['total_bikes_to_deliver']} bikes",
                )

        st.markdown("---")

        if active_routes:
            st.markdown("### Current Assignment")
            route = active_routes[0]

            col1, col2 = st.columns(2)

            with col1:
                st.markdown(f"**Truck:** {route['truck_id']}")
                st.markdown(f"**Status:** {render_status_badge(route['status'])}")
                st.markdown(f"**Total Bikes:** {route['total_bikes_to_deliver']}")
                st.markdown(f"**Distance:** {route['total_distance_km']:.1f} km")

            with col2:
                st.markdown(f"**Stops:** {len(route['stops'])}")

                # Count completed stops
                completed_stops = sum(1 for s in route["stops"] if s["status"] == "completed")
                st.markdown(f"**Completed:** {completed_stops}/{len(route['stops'])}")

                progress = completed_stops / len(route["stops"]) if route["stops"] else 0
                st.progress(progress, text=f"{int(progress * 100)}%")

            st.markdown("---")

            # Next stop
            pending_stops = [s for s in route["stops"] if s["status"] not in ["completed", "skipped"]]
            if pending_stops:
                next_stop = pending_stops[0]
                st.markdown("### Next Stop")

                col1, col2, col3 = st.columns(3)

                with col1:
                    st.write(f"**Stop {next_stop['sequence']}**")
                    st.write(f"{next_stop['station_name']}")

                with col2:
                    st.write(f"Type: {next_stop['stop_type'].upper()}")
                    st.write(f"Planned: {next_stop['planned_bikes']} bikes")

                with col3:
                    if next_stop["status"] == "pending":
                        if st.button("👉 Arrive at Stop"):
                            if client.arrive_at_stop(route["route_id"], next_stop["stop_id"]):
                                st.success("Arrived!")
                                st.rerun()
                    else:
                        st.write(f"Status: {render_status_badge(next_stop['status'])}")

        else:
            st.info("No active routes. Check 'My Routes' tab for pending assignments.")

    # ========================================================================
    # Tab 2: My Routes
    # ========================================================================

    with tab_routes:
        st.markdown("## My Routes")

        # Tabs for different statuses
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            show_pending = st.checkbox("Pending", value=True)
        with col2:
            show_active = st.checkbox("Active", value=True)
        with col3:
            show_completed = st.checkbox("Completed")
        with col4:
            show_cancelled = st.checkbox("Cancelled")

        my_routes = client.get_my_routes() or []

        # Filter routes
        filtered_routes = []
        for route in my_routes:
            if route["status"] == "pending" and show_pending:
                filtered_routes.append(route)
            elif route["status"] == "active" and show_active:
                filtered_routes.append(route)
            elif route["status"] == "completed" and show_completed:
                filtered_routes.append(route)
            elif route["status"] == "cancelled" and show_cancelled:
                filtered_routes.append(route)

        if filtered_routes:
            for route in filtered_routes:
                st.markdown(f"### Route {route['route_id']}")

                col1, col2, col3, col4 = st.columns(4)

                with col1:
                    st.metric("Truck", route["truck_id"])

                with col2:
                    st.metric("Status", render_status_badge(route["status"]))

                with col3:
                    st.metric("Stops", len(route["stops"]))

                with col4:
                    st.metric("Bikes", route["total_bikes_to_deliver"])

                # Stops table
                stops_data = []
                for stop in route["stops"]:
                    stops_data.append(
                        {
                            "Seq": stop["sequence"],
                            "Station": stop["station_name"],
                            "Type": stop["stop_type"].upper(),
                            "Planned": stop["planned_bikes"],
                            "Actual": stop["actual_bikes"] or "-",
                            "Status": render_status_badge(stop["status"]),
                        }
                    )

                df = pd.DataFrame(stops_data)
                st.dataframe(df, use_container_width=True, hide_index=True)

                # Action buttons
                if route["status"] == "active":
                    # Find first pending stop
                    pending_stops = [s for s in route["stops"] if s["status"] not in ["completed", "skipped"]]

                    if pending_stops:
                        stop = pending_stops[0]

                        col1, col2, col3 = st.columns(3)

                        with col1:
                            if st.button("👉 Arrive", key=f"arrive_{stop['stop_id']}"):
                                if client.arrive_at_stop(route["route_id"], stop["stop_id"]):
                                    st.success("Arrived!")
                                    st.rerun()

                        if stop["status"] == "in_progress":
                            with col2:
                                actual_bikes = st.number_input(
                                    "Bikes transferred:",
                                    min_value=0,
                                    value=stop["planned_bikes"],
                                    key=f"bikes_{stop['stop_id']}",
                                )

                            with col3:
                                if st.button("✅ Complete", key=f"complete_{stop['stop_id']}"):
                                    if client.complete_stop(route["route_id"], stop["stop_id"], actual_bikes):
                                        st.success("Stop completed!")
                                        st.rerun()

                    # Complete route button
                    if all(s["status"] in ["completed", "skipped"] for s in route["stops"]):
                        st.markdown("---")
                        if st.button("🏁 Complete Route", key=f"complete_route_{route['route_id']}"):
                            if client.complete_route(route["route_id"]):
                                st.success("Route completed!")
                                st.rerun()

                st.markdown("---")
        else:
            st.info("No routes found with selected filters")

    # ========================================================================
    # Tab 3: Route Map
    # ========================================================================

    with tab_map:
        st.markdown("## Route Map")

        my_routes = client.get_my_routes() or []

        if my_routes:
            route_options = {r["route_id"]: f"Route {r['route_id']} ({r['truck_id']})" for r in my_routes}

            selected_route_id = st.selectbox(
                "Select Route",
                options=list(route_options.keys()),
                format_func=lambda x: route_options[x],
            )

            selected_route = next(r for r in my_routes if r["route_id"] == selected_route_id)

            # Prepare stops with coordinates
            stops_with_coords = []
            for stop in selected_route["stops"]:
                # Get station detail to get coordinates
                # For now, use placeholder (in real app, would fetch station coords)
                stops_with_coords.append(
                    {
                        "sequence": stop["sequence"],
                        "station_name": stop["station_name"],
                        "latitude": 40.7128 + (stop["sequence"] * 0.01),  # Placeholder
                        "longitude": -74.0060 + (stop["sequence"] * 0.01),  # Placeholder
                        "stop_type": stop["stop_type"],
                        "status": stop["status"],
                    }
                )

            # Render map
            render_route_map(stops_with_coords)

            st.markdown("---")
            st.info("⚠️ Map coordinates are placeholders. Real app would use actual station locations.")
        else:
            st.info("No routes available")

    # ========================================================================
    # Tab 4: History
    # ========================================================================

    with tab_history:
        st.markdown("## Route History")

        my_routes = client.get_my_routes() or []
        completed = [r for r in my_routes if r["status"] == "completed"]

        if completed:
            st.markdown(f"### {len(completed)} Completed Routes")

            for route in sorted(completed, key=lambda r: r["created_at"], reverse=True):
                col1, col2, col3, col4 = st.columns(4)

                with col1:
                    st.write(f"**Route {route['route_id']}**")

                with col2:
                    st.write(f"Truck: {route['truck_id']}")

                with col3:
                    st.write(f"Stops: {len(route['stops'])}")

                with col4:
                    st.write(f"Date: {route['created_at'][:10]}")

                st.markdown("---")
        else:
            st.info("No completed routes yet")
