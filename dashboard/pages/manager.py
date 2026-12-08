"""Manager/Admin Operations Dashboard."""

import streamlit as st
import pandas as pd
from datetime import datetime, timedelta
from dashboard.api_client import get_api_client
from dashboard.auth import get_current_user as get_auth_user
from dashboard.components import (
    render_metric_card,
    render_status_badge,
    render_priority_badge,
    render_severity_badge,
    render_data_table,
    render_summary_metrics,
    render_station_map,
)


def render():
    """Render manager/admin dashboard."""
    user = get_auth_user()
    client = get_api_client()

    st.title("🏢 Operations Dashboard")
    st.markdown(f"**Role:** {user['role'].upper()}")

    # ========================================================================
    # Tabs
    # ========================================================================

    tab_overview, tab_stations, tab_anomalies, tab_recommendations, tab_routes, tab_health = st.tabs(
        [
            "Overview",
            "Stations",
            "Anomalies",
            "Recommendations",
            "Routes",
            "System Health",
        ]
    )

    # ========================================================================
    # Tab 1: Overview
    # ========================================================================

    with tab_overview:
        st.markdown("## System Overview")

        # Fetch data
        anomalies = client.get_anomalies(limit=100) or []
        recommendations = client.get_recommendations(limit=100) or []
        routes = client.get_routes(limit=100) or []
        stations = client.get_stations(limit=500) or []

        # Summary metrics
        col1, col2, col3, col4 = st.columns(4)

        with col1:
            st.metric("Total Stations", len(stations))

        with col2:
            st.metric("Active Anomalies", len([a for a in anomalies if a["lifecycle_status"] == "active"]))

        with col3:
            st.metric("Pending Recommendations", len([r for r in recommendations if r["status"] == "pending"]))

        with col4:
            st.metric("Active Routes", len([ro for ro in routes if ro["status"] == "active"]))

        st.markdown("---")

        # Recent activity
        col1, col2 = st.columns(2)

        with col1:
            st.markdown("### Recent Anomalies")
            if anomalies:
                recent_anomalies = sorted(anomalies, key=lambda x: x["detected_at"], reverse=True)[:5]
                for anom in recent_anomalies:
                    st.write(
                        f"{render_severity_badge(anom['severity'])} "
                        f"Station {anom['station_id']} - {anom['anomaly_type']}"
                    )
            else:
                st.info("No anomalies detected")

        with col2:
            st.markdown("### Pending Approvals")
            if recommendations:
                pending = [r for r in recommendations if r["status"] == "pending"][:5]
                for rec in pending:
                    st.write(
                        f"{render_priority_badge(rec['priority'])} "
                        f"{rec['source_station_id']} → {rec['target_station_id']} "
                        f"({rec['suggested_bike_count']} bikes)"
                    )
            else:
                st.info("No pending recommendations")

    # ========================================================================
    # Tab 2: Stations
    # ========================================================================

    with tab_stations:
        st.markdown("## Station Management")

        col1, col2 = st.columns([2, 1])

        with col2:
            # Filters
            st.markdown("### Filters")
            search_station = st.text_input("Station ID or Name", key="station_search")

        with col1:
            # Station Map
            st.markdown("### Station Map")
            stations = client.get_stations(limit=500) or []

            # Add live status to stations
            stations_with_status = []
            for station in stations:
                status = client.get_station_status(station["station_id"])
                if status:
                    station.update(status)
                stations_with_status.append(station)

            render_station_map(stations_with_status)

        st.markdown("---")

        # Stations table
        st.markdown("### All Stations")
        if stations_with_status:
            df = pd.DataFrame(
                [
                    {
                        "ID": s.get("station_id", ""),
                        "Name": s.get("station_name", ""),
                        "Bikes": s.get("available_bikes", "?"),
                        "Docks": s.get("available_docks", "?"),
                        "Occupancy": f"{s.get('occupancy_percent', 0):.0f}%",
                        "Status": render_status_badge(s.get("is_operational", False) and "ok" or "offline"),
                    }
                    for s in stations_with_status
                ]
            )
            st.dataframe(df, use_container_width=True)

    # ========================================================================
    # Tab 3: Anomalies
    # ========================================================================

    with tab_anomalies:
        st.markdown("## Anomaly Monitoring")

        col1, col2, col3 = st.columns(3)

        with col1:
            severity_filter = st.selectbox("Severity", ["All", "low", "medium", "high", "critical"])

        with col2:
            status_filter = st.selectbox("Status", ["All", "new", "active", "escalated", "resolved"])

        with col3:
            st.write("")  # Spacer

        # Fetch filtered anomalies
        anomalies = client.get_anomalies(
            severity=None if severity_filter == "All" else severity_filter,
            status_filter=None if status_filter == "All" else status_filter,
            limit=100,
        ) or []

        if anomalies:
            st.markdown(f"### Found {len(anomalies)} Anomalies")

            for anom in anomalies:
                col1, col2, col3, col4, col5 = st.columns([1, 2, 1, 1, 1])

                with col1:
                    st.write(render_severity_badge(anom["severity"]))

                with col2:
                    st.write(f"**{anom['anomaly_type']}** - Station {anom['station_id']}")

                with col3:
                    st.write(render_status_badge(anom["lifecycle_status"]))

                with col4:
                    st.write(f"{anom['observed_value']:.1f} / {anom['expected_value']:.1f}")

                with col5:
                    new_status = st.selectbox(
                        "Change to:",
                        ["No change", "active", "escalated", "resolved", "expired"],
                        key=f"anomaly_{anom['anomaly_id']}",
                    )

                    if new_status != "No change":
                        if client.update_anomaly_status(anom["anomaly_id"], new_status):
                            st.success("Updated!")
                            st.rerun()

                st.markdown("---")
        else:
            st.info("No anomalies found")

    # ========================================================================
    # Tab 4: Recommendations
    # ========================================================================

    with tab_recommendations:
        st.markdown("## Recommendation Management")

        col1, col2, col3 = st.columns(3)

        with col1:
            priority_filter = st.selectbox("Priority", ["All", "low", "medium", "high", "critical"])

        with col2:
            status_filter = st.selectbox("Status", ["All", "pending", "accepted", "rejected", "completed"])

        with col3:
            st.write("")  # Spacer

        # Fetch recommendations
        recommendations = client.get_recommendations(
            priority=None if priority_filter == "All" else priority_filter,
            status_filter=None if status_filter == "All" else status_filter,
            limit=100,
        ) or []

        if recommendations:
            st.markdown(f"### Found {len(recommendations)} Recommendations")

            for rec in recommendations:
                col1, col2, col3, col4, col5 = st.columns([1, 2, 1, 1, 1])

                with col1:
                    st.write(render_priority_badge(rec["priority"]))

                with col2:
                    st.write(
                        f"**{rec['source_station_id']} → {rec['target_station_id']}** "
                        f"({rec['suggested_bike_count']} bikes)"
                    )

                with col3:
                    st.write(render_status_badge(rec["status"]))

                with col4:
                    st.write(f"Score: {rec['priority_score']:.2f}")

                with col5:
                    if rec["status"] == "pending":
                        if st.button("✅ Approve", key=f"approve_{rec['recommendation_id']}"):
                            if client.approve_recommendation(rec["recommendation_id"]):
                                st.success("Approved!")
                                st.rerun()

                        if st.button("❌ Reject", key=f"reject_{rec['recommendation_id']}"):
                            reason = st.text_input("Reason:", key=f"reason_{rec['recommendation_id']}")
                            if reason:
                                if client.reject_recommendation(rec["recommendation_id"], reason):
                                    st.success("Rejected!")
                                    st.rerun()

                st.markdown("---")
        else:
            st.info("No recommendations found")

    # ========================================================================
    # Tab 5: Routes
    # ========================================================================

    with tab_routes:
        st.markdown("## Route Management")

        col1, col2 = st.columns(2)

        with col1:
            status_filter = st.selectbox("Status", ["All", "pending", "active", "completed", "cancelled"])

        with col2:
            st.write("")  # Spacer

        # Fetch routes
        routes = client.get_routes(
            status_filter=None if status_filter == "All" else status_filter,
            limit=50,
        ) or []

        if routes:
            st.markdown(f"### Found {len(routes)} Routes")

            for route in routes:
                col1, col2, col3, col4, col5 = st.columns([1, 2, 1, 1, 1])

                with col1:
                    st.write(f"**{route['truck_id']}**")

                with col2:
                    st.write(
                        f"{route['total_bikes_to_deliver']} bikes | "
                        f"{route['total_distance_km']:.1f} km"
                    )

                with col3:
                    st.write(render_status_badge(route["status"]))

                with col4:
                    if route["driver_id"]:
                        st.write(f"Driver: {route['driver_id']}")
                    else:
                        st.write("No driver")

                with col5:
                    if route["status"] == "pending":
                        if st.button("▶️ Start", key=f"start_{route['route_id']}"):
                            if client.start_route(route["route_id"]):
                                st.success("Started!")
                                st.rerun()

                st.markdown("---")
        else:
            st.info("No routes found")

    # ========================================================================
    # Tab 6: System Health
    # ========================================================================

    with tab_health:
        st.markdown("## System Health")

        health = client.get_services_health()

        if health:
            status = health.get("status", "unknown")
            status_color = "🟢" if status == "healthy" else "🟡" if status == "degraded" else "🔴"

            col1, col2, col3 = st.columns(3)

            with col1:
                st.metric("Overall Status", f"{status_color} {status.upper()}")

            with col2:
                st.metric("API Version", health.get("version", "?"))

            with col3:
                st.metric("Last Check", datetime.now().strftime("%H:%M:%S"))

            st.markdown("---")
            st.markdown("### Service Status")

            services = health.get("services", {})
            for service_name, service_info in services.items():
                col1, col2, col3 = st.columns([1, 2, 1])

                with col1:
                    status_badge = "🟢" if service_info["status"] == "ok" else "🔴"
                    st.write(f"{status_badge} {service_info['name']}")

                with col2:
                    st.write(service_info["details"])

                with col3:
                    st.write(service_info["checked_at"][:19])  # Truncate timestamp
        else:
            st.error("Could not fetch health status")
