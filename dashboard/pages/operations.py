"""Manager and admin operational dashboard sections."""

from typing import Any

import pandas as pd
import streamlit as st

from dashboard.api_client import get_api_client
from dashboard.components import (
    render_priority_badge,
    render_route_map,
    render_severity_badge,
    render_status_badge,
)


def _display_station(name: Any, station_id: Any) -> str:
    return f"{name or 'Station name unavailable'} (ID: {station_id})"


def _display_value(value: Any) -> str:
    return "N/A" if value is None else str(value)


def render_section(section: str) -> None:
    user = st.session_state.get("user") or {}
    st.caption(f"Signed in as {user.get('full_name', 'User')} · {user.get('role', '').title()}")
    if section == "Overview":
        _render_overview()
    elif section == "Anomalies":
        _render_anomalies()
    elif section == "Recommendations":
        _render_recommendations()
    elif section == "Routes":
        _render_routes()
    elif section == "System Health":
        _render_system_health()
    elif section == "Agent Execution":
        from dashboard.pages.agent_execution import render

        render()
    else:
        st.error("Unknown operational section.")


def _render_overview() -> None:
    st.title("System Overview")
    overview = get_api_client().get_dashboard_overview()
    if not overview:
        return

    metrics = overview["metrics"]
    metric_rows = [
        [
            ("Total Stations", metrics["total_stations"]),
            ("Stations with Live Data", metrics["stations_with_live_data"]),
            ("Stations Without Live Data", metrics["stations_without_live_data"]),
            ("Historical Hourly Metrics", metrics["total_historical_metrics"]),
        ],
        [
            ("Anomalies in Last 24 Hours", metrics["recent_anomalies"]),
            ("Critical Anomalies in Last 24 Hours", metrics["critical_anomalies"]),
            ("Pending Recommendations", metrics["pending_recommendations"]),
            ("Active Agent Runs", metrics["active_agent_runs"]),
        ],
    ]
    for row in metric_rows:
        columns = st.columns(len(row))
        for column, (label, value) in zip(columns, row):
            column.metric(label, value)
    st.caption(
        "Historical demand metrics are not current bike availability. "
        "Live counts come from the Citi Bike GBFS feed."
    )

    latest = overview.get("latest_successful_agent_run")
    if latest:
        st.write(
            "Latest successful agent run:",
            latest["agent_name"],
            f"(completed {latest['completed_at']})",
        )
    else:
        st.info("No successful agent run is recorded yet.")

    data_updates = overview["latest_data_update"]
    update_columns = st.columns(3)
    update_columns[0].caption(
        f"Latest historical metric: {_display_value(data_updates['historical_metrics'])}"
    )
    update_columns[1].caption(
        f"Latest persisted realtime snapshot: "
        f"{_display_value(data_updates['persisted_realtime_snapshot'])}"
    )
    update_columns[2].caption(
        f"Latest GBFS update: {_display_value(data_updates['gbfs_feed'])}"
    )

    left, right = st.columns(2)
    with left:
        st.subheader("Recent Anomalies")
        for anomaly in overview.get("recent_anomalies", []):
            st.write(
                f"{render_severity_badge(anomaly['severity'])} "
                f"{_display_station(anomaly['station_name'], anomaly['station_id'])} · "
                f"{anomaly['anomaly_type']} · observed "
                f"{_display_value(anomaly['observed_value'])}, expected "
                f"{_display_value(anomaly['expected_value'])} · "
                f"{anomaly['detected_at']}"
            )
        if not overview.get("recent_anomalies"):
            st.info("No anomaly records are available.")

    with right:
        st.subheader("Pending Approvals")
        for recommendation in overview.get("pending_approvals", []):
            st.write(
                f"{render_priority_badge(recommendation['priority'])} "
                f"{_display_station(recommendation['source_station_name'], recommendation['source_station_id'])} "
                f"→ {_display_station(recommendation['target_station_name'], recommendation['target_station_id'])} · "
                f"{_display_value(recommendation['suggested_bike_count'])} bikes · "
                f"{recommendation['created_at']}"
            )
            st.caption(recommendation.get("explanation") or "No explanation recorded.")
        if not overview.get("pending_approvals"):
            st.info("No pending recommendations.")


def _render_anomalies() -> None:
    st.title("Anomaly Monitoring")
    filter_columns = st.columns(2)
    severity = filter_columns[0].selectbox(
        "Severity", ["All", "low", "medium", "high", "critical"]
    )
    lifecycle = filter_columns[1].selectbox(
        "Lifecycle status", ["All", "new", "active", "escalated", "resolved", "expired"]
    )
    anomalies = get_api_client().get_anomalies(
        severity=None if severity == "All" else severity,
        status_filter=None if lifecycle == "All" else lifecycle,
        limit=100,
    )
    if anomalies is None:
        return
    if not anomalies:
        st.info("No anomalies match these filters.")
        return

    for anomaly in anomalies:
        title = (
            f"{anomaly['severity'].title()} · "
            f"{anomaly.get('station_name') or 'Station name unavailable'} "
            f"({anomaly['station_id']}) · {anomaly['anomaly_type']}"
        )
        with st.expander(title):
            st.write(f"Status: {render_status_badge(anomaly['lifecycle_status'])}")
            st.write(
                f"Observed: {_display_value(anomaly['observed_value'])} · "
                f"Expected: {_display_value(anomaly['expected_value'])} · "
                f"Detected: {anomaly['detected_at']}"
            )
            if anomaly["lifecycle_status"] not in {"resolved", "expired"}:
                options = ["No change", "active", "escalated", "resolved", "expired"]
                new_status = st.selectbox(
                    "Update lifecycle",
                    options,
                    key=f"anomaly_status_{anomaly['anomaly_id']}",
                )
                if new_status != "No change" and st.button(
                    "Save status",
                    key=f"save_anomaly_{anomaly['anomaly_id']}",
                ):
                    if get_api_client().update_anomaly_status(
                        anomaly["anomaly_id"], new_status
                    ):
                        st.success("Anomaly status updated.")
                        st.rerun()


def _render_recommendations() -> None:
    st.title("Recommendation Management")
    columns = st.columns(2)
    priority = columns[0].selectbox(
        "Priority", ["All", "low", "medium", "high", "critical"]
    )
    status_filter = columns[1].selectbox(
        "Approval status", ["All", "pending", "accepted", "rejected", "completed"]
    )
    recommendations = get_api_client().get_recommendations(
        priority=None if priority == "All" else priority,
        status_filter=None if status_filter == "All" else status_filter,
        limit=100,
    )
    if recommendations is None:
        return
    if not recommendations:
        st.info("No recommendations match these filters.")
        return

    for recommendation in recommendations:
        source = _display_station(
            recommendation.get("source_station_name"),
            recommendation["source_station_id"],
        )
        target = _display_station(
            recommendation.get("target_station_name"),
            recommendation["target_station_id"],
        )
        with st.expander(
            f"{recommendation['priority'].title()} · {source} → {target} · "
            f"{recommendation['suggested_bike_count']} bikes"
        ):
            st.write(f"Approval status: {render_status_badge(recommendation['status'])}")
            st.write(f"Created: {recommendation['created_at']}")
            st.write(recommendation.get("explanation") or "No reason recorded.")
            if recommendation["status"] == "pending":
                first, second = st.columns(2)
                if first.button(
                    "Approve",
                    key=f"approve_{recommendation['recommendation_id']}",
                ):
                    if get_api_client().approve_recommendation(
                        recommendation["recommendation_id"]
                    ):
                        st.success("Recommendation approved.")
                        st.rerun()
                reason = second.text_input(
                    "Rejection reason",
                    key=f"reject_reason_{recommendation['recommendation_id']}",
                )
                if second.button(
                    "Reject",
                    key=f"reject_{recommendation['recommendation_id']}",
                ):
                    if not reason.strip():
                        st.error("Enter a rejection reason.")
                    elif get_api_client().reject_recommendation(
                        recommendation["recommendation_id"], reason
                    ):
                        st.success("Recommendation rejected.")
                        st.rerun()


def _render_routes() -> None:
    st.title("Routes")
    client = get_api_client()
    status_filter = st.selectbox(
        "Route status",
        ["All", "pending", "active", "completed", "cancelled", "failed"],
    )
    routes = client.get_routes(
        status_filter=None if status_filter == "All" else status_filter,
        limit=100,
    )
    if routes is None:
        return
    if not routes:
        st.info(
            "No route records exist yet. Generation requires accepted "
            "recommendations and an explicit starting station."
        )
    else:
        labels = {
            route["route_id"]: (
                f"Route {route['route_id']} · {route['truck_id']} · "
                f"{route['status']}"
            )
            for route in routes
        }
        route_id = st.selectbox(
            "Select route",
            list(labels),
            format_func=lambda value: labels[value],
        )
        route = client.get_route_detail(route_id)
        if route:
            st.write(
                f"Status: {render_status_badge(route['status'])} · "
                f"Truck: {route['truck_id']} · "
                f"Distance: {_display_value(route['total_distance_km'])} km · "
                f"Estimated time: {_display_value(route['estimated_time_minutes'])} min"
            )
            if route.get("routing_method"):
                st.caption(
                    f"Method: {route['routing_method']}; estimated straight-line "
                    "distance excludes the return leg."
                )
            stops = route.get("stops", [])
            rows = [
                {
                    "Sequence": stop["sequence"],
                    "Station": stop.get("station_name") or "Name unavailable",
                    "Station ID": stop["station_id"],
                    "Type": stop["stop_type"],
                    "Bikes": stop["planned_bikes"],
                    "Status": stop["status"],
                }
                for stop in stops
            ]
            if rows:
                st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
            map_stops = []
            if (
                route.get("starting_latitude") is not None
                and route.get("starting_longitude") is not None
            ):
                map_stops.append(
                    {
                        "sequence": 0,
                        "station_name": route.get("starting_station_name"),
                        "station_id": route.get("starting_station_id"),
                        "latitude": route["starting_latitude"],
                        "longitude": route["starting_longitude"],
                        "stop_type": "start",
                        "status": "start",
                    }
                )
            map_stops.extend(stops)
            if map_stops and all(
                stop.get("latitude") is not None
                and stop.get("longitude") is not None
                for stop in map_stops
            ):
                render_route_map(map_stops)
            elif stops:
                st.warning(
                    "The route map is unavailable because one or more station "
                    "coordinates are missing."
                )

    st.markdown("---")
    _render_route_creation(client)


def _render_route_creation(client) -> None:
    st.subheader("Generate Route")
    resources = client.get_route_resources()
    if resources is None:
        return
    trucks = resources["trucks"]
    recommendations = resources["recommendations"]
    if not recommendations:
        pending = client.get_recommendations(status_filter="pending", limit=100)
        if pending:
            st.info(
                f"{len(pending)} recommendation(s) are pending. Approve eligible "
                "recommendations before generating a route."
            )
        else:
            st.info("No unassigned accepted recommendations are available.")
        return
    if not trucks:
        st.warning("No active trucks are available for route generation.")
        return

    recommendation_labels = {
        row["recommendation_id"]: (
            f"{row.get('source_station_name') or 'Source name unavailable'} "
            f"({row['source_station_id']}) → "
            f"{row.get('target_station_name') or 'Target name unavailable'} "
            f"({row['target_station_id']}) · {row['suggested_bike_count']} bikes"
        )
        for row in recommendations
    }
    selected_ids = st.multiselect(
        "Accepted recommendations",
        options=list(recommendation_labels),
        format_func=lambda value: recommendation_labels[value],
    )
    truck_by_id = {truck["truck_id"]: truck for truck in trucks}
    truck_id = st.selectbox(
        "Active truck",
        options=list(truck_by_id),
        format_func=lambda value: (
            f"{truck_by_id[value].get('truck_name') or value} "
            f"({value}, capacity {truck_by_id[value]['capacity']})"
        ),
    )

    station_search = st.text_input("Search for the truck's starting station")
    stations = None
    if station_search.strip():
        station_page = client.get_station_catalog_page(
            limit=100,
            offset=0,
            search=station_search.strip(),
        )
        if station_page:
            stations = [
                station
                for station in station_page["items"]
                if station.get("historical_station_id")
            ]
    if stations:
        station_by_id = {
            station["historical_station_id"]: station for station in stations
        }
        starting_station_id = st.selectbox(
            "Starting station",
            options=list(station_by_id),
            format_func=lambda value: (
                f"{station_by_id[value]['station_name']} "
                f"({value}; GBFS {station_by_id[value]['station_id']})"
            ),
        )
    else:
        starting_station_id = None
        if station_search.strip():
            st.info(
                "No uniquely mapped historical station matched that search. "
                "Use an exact current station name or choose another location."
            )

    st.caption(
        f"Uses nearest-next recommendation-pair ordering, a "
        f"{resources['max_route_distance_km']:.0f} km straight-line distance "
        "limit, and the selected station as the truck's start. No return leg "
        "is included in the estimate."
    )
    confirmed = st.checkbox(
        "I confirm these accepted recommendations should be assigned to this route."
    )
    if st.button(
        "Create route",
        type="primary",
        disabled=not (selected_ids and starting_station_id and confirmed),
    ):
        created = client.create_route(
            selected_ids,
            truck_id,
            starting_station_id,
        )
        if created:
            st.success(f"Route {created['route_id']} created.")
            st.rerun()


def _render_system_health() -> None:
    st.title("System Health")
    health = get_api_client().get_services_health()
    if not health:
        return
    st.metric("Overall status", health.get("status", "unknown").upper())
    services = health.get("services", {})
    if not services:
        st.info("No service checks were returned.")
        return
    rows = [
        {
            "Service": details.get("name", name),
            "Status": details.get("status", "unknown"),
            "Details": details.get("details", ""),
            "Checked at": details.get("checked_at", ""),
        }
        for name, details in services.items()
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    if services.get("gbfs", {}).get("status") != "ok":
        st.warning("Live station availability is currently unavailable.")
