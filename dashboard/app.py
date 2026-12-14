import os
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import pandas as pd
import requests
import streamlit as st

# ============================================================
# CONFIGURATION
# ============================================================

API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://127.0.0.1:8000",
).rstrip("/")

REQUEST_TIMEOUT_SECONDS = 15
METRICS_LIMIT = 10000

st.set_page_config(
    page_title="BikeFlow | Analytics",
    page_icon="🚲",
    layout="wide",
    initial_sidebar_state="collapsed",
)


# ============================================================
# DESIGN SYSTEM
# ============================================================

st.markdown(
    """

<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&display=swap');

:root {
    --bg: #101824;
    --surface: #192536;
    --surface-hover: #22334A;
    --input-bg: #1D2B3D;
    --border: #2B3D53;
    --text: #E8EEF6;
    --muted: #A3B1C2;
    --subtle: #778BA3;
    --accent: #6C9BD2;
    --accent-hover: #83AFE0;
    --accent-soft: #253D59;
    --positive: #82B8A5;
    --negative: #D99595;
}

html, body, [class*="css"] {
    font-family: 'DM Sans', sans-serif;
}

.stApp,
[data-testid="stAppViewContainer"] {
    background: var(--bg);
    color: var(--text);
}

[data-testid="stHeader"] {
    background: transparent;
}

.block-container {
    max-width: 1500px;
    padding: 2rem 2.5rem 3rem;
}

/* Header */

.topbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding-bottom: 22px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 30px;
}

.brand {
    color: var(--text);
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.6px;
}

.brand-mark {
    color: var(--accent);
    margin-right: 8px;
}

.topbar-note {
    color: var(--muted);
    font-size: 12px;
}

.page-heading {
    color: var(--text);
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.8px;
    margin: 0;
}

.page-subtitle {
    color: var(--muted);
    font-size: 13px;
    margin-top: 7px;
    margin-bottom: 25px;
}

/* Sections */

.section-heading {
    color: var(--text);
    font-size: 17px;
    font-weight: 600;
    margin-top: 27px;
    margin-bottom: 5px;
}

.section-caption {
    color: var(--muted);
    font-size: 12px;
    margin-bottom: 15px;
}

/* Widget labels */

[data-testid="stWidgetLabel"],
[data-testid="stWidgetLabel"] p,
.stMarkdown label {
    color: #D5DFEA !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    opacity: 1 !important;
}

/* Input surfaces */

[data-baseweb="input"] > div,
[data-baseweb="select"] > div {
    background: var(--input-bg) !important;
    border: 1px solid var(--border) !important;
    border-radius: 8px !important;
}

[data-baseweb="input"] input,
[data-baseweb="select"] input {
    color: var(--text) !important;
}

[data-baseweb="select"] span {
    color: var(--text) !important;
}

[data-baseweb="input"] > div:focus-within,
[data-baseweb="select"] > div:focus-within {
    border-color: var(--accent) !important;
    box-shadow: 0 0 0 1px var(--accent) !important;
}

/* Dropdowns and date picker */

[data-baseweb="popover"],
[data-baseweb="menu"] {
    background: var(--surface) !important;
    color: var(--text) !important;
}

[data-baseweb="menu"] li {
    color: var(--text) !important;
}

[data-baseweb="menu"] li:hover {
    background: var(--surface-hover) !important;
}

/* Panels */

[data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    box-shadow: none;
}

/* Metrics */

[data-testid="stMetric"] {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 19px 20px;
    min-height: 115px;
}

[data-testid="stMetricLabel"],
[data-testid="stMetricLabel"] p {
    color: var(--muted) !important;
    font-size: 12px !important;
    font-weight: 500 !important;
}

[data-testid="stMetricValue"] {
    color: var(--text) !important;
    font-size: 27px !important;
    font-weight: 700 !important;
}

/* Buttons */

.stButton button,
.stFormSubmitButton button,
.stDownloadButton button {
    background: var(--accent) !important;
    color: #101824 !important;
    border: 1px solid var(--accent) !important;
    border-radius: 8px !important;
    font-weight: 700 !important;
    min-height: 40px;
    transition: background 0.2s ease, border-color 0.2s ease;
}

.stButton button:hover,
.stFormSubmitButton button:hover,
.stDownloadButton button:hover {
    background: var(--accent-hover) !important;
    border-color: var(--accent-hover) !important;
    color: #101824 !important;
}

/* Charts */

[data-testid="stVegaLiteChart"],
[data-testid="stLineChart"] {
    border-radius: 8px;
}

/* Tables */

[data-testid="stDataFrame"] {
    border: 1px solid var(--border);
    border-radius: 8px;
}

/* Text */

[data-testid="stCaptionContainer"] {
    color: var(--muted);
}

.stMarkdown p {
    color: var(--text);
}

/* Alerts */

[data-testid="stAlert"] {
    border-radius: 8px;
}

/* Footer */

.footer {
    border-top: 1px solid var(--border);
    margin-top: 38px;
    padding-top: 18px;
    color: var(--subtle);
    font-size: 11px;
    text-align: center;
}



</style>

    """,
    unsafe_allow_html=True,
)


# ============================================================
# API HELPERS
# ============================================================


def get_api_data(
    path: str,
    params: Optional[dict] = None,
) -> Any:
    response = requests.get(
        f"{API_BASE_URL}{path}",
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


def post_api_data(path: str, payload: dict) -> Any:
    response = requests.post(
        f"{API_BASE_URL}{path}",
        json=payload,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


# ============================================================
# HEADER
# ============================================================

st.markdown(
    """
    <div class="topbar">
        <div class="brand">
            <span class="brand-mark">●</span>BikeFlow
        </div>
        <div class="topbar-note">
            INTELLIGENT BIKE-SHARING ANALYTICS
        </div>
    </div>

    <div class="page-heading">Station Activity</div>
    <div class="page-subtitle">
        Monitor historical demand, returns and station movement.
    </div>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# LOAD FILTER OPTIONS
# ============================================================

try:
    with st.spinner("Connecting to BikeFlow API..."):
        station_response = get_api_data(
            "/stations",
            {"limit": 10000},
        )
        date_range = get_api_data("/metrics/date-range")

except requests.RequestException as exc:
    st.error(f"Unable to connect to the BikeFlow API: {exc}")
    st.caption("Check that the API service is running on port 8000.")
    st.stop()


stations: List[Dict[str, Any]] = station_response["items"]

start_available = (
    date.fromisoformat(date_range["start_date"]) if date_range["start_date"] else None
)

end_available = (
    date.fromisoformat(date_range["end_date"]) if date_range["end_date"] else None
)

if start_available and end_available:
    default_end = end_available
    default_start = max(
        start_available,
        default_end - timedelta(days=6),
    )
else:
    default_end = date.today()
    default_start = default_end - timedelta(days=6)


station_labels = {"All stations": None}

for station in stations:
    name = station["station_name"] or "Unnamed station"
    station_labels[f"{name} ({station['station_id']})"] = station["station_id"]


# ============================================================
# FILTER PANEL
# ============================================================

st.markdown(
    '<div class="section-heading">Filters</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-caption">'
    "Choose a date range and station to explore activity."
    "</div>",
    unsafe_allow_html=True,
)

with st.container(border=True):

    with st.form("dashboard_filters"):
        filter1, filter2, filter3 = st.columns(
            [1.3, 1.3, 0.8],
            vertical_alignment="bottom",
        )

        with filter1:
            selected_dates = st.date_input(
                "Date range (UTC)",
                value=(default_start, default_end),
                min_value=start_available,
                max_value=end_available,
            )

        with filter2:
            selected_station_label = st.selectbox(
                "Station",
                list(station_labels.keys()),
            )

        with filter3:
            submitted = st.form_submit_button(
                "Apply filters",
                type="primary",
                use_container_width=True,
            )


# The first visit uses the default dates automatically.
# Subsequent form submissions update the selected filters.

if "filters_initialized" not in st.session_state:
    st.session_state.filters_initialized = True
    st.session_state.active_dates = (
        default_start,
        default_end,
    )
    st.session_state.active_station = "All stations"

if submitted:
    if not isinstance(selected_dates, (tuple, list)) or len(selected_dates) != 2:
        st.warning("Please select both dates.")
        st.stop()

    st.session_state.active_dates = tuple(selected_dates)
    st.session_state.active_station = selected_station_label


start_date, end_date = st.session_state.active_dates
selected_station_label = st.session_state.active_station

if start_date > end_date:
    st.warning("The start date must be before the end date.")
    st.stop()


# ============================================================
# FETCH METRICS
# ============================================================

params = {
    "start_date": start_date.isoformat(),
    "end_date": end_date.isoformat(),
    "limit": METRICS_LIMIT,
}

selected_station_id = station_labels[selected_station_label]

if selected_station_id is not None:
    params["station_id"] = selected_station_id

try:
    with st.spinner("Loading station activity..."):
        metric_response = get_api_data("/metrics", params)

except requests.RequestException as exc:
    st.error(f"Unable to load station metrics: {exc}")
    st.stop()


metrics = metric_response["items"]

if not metrics:
    st.info("No activity was found for the selected filters.")
    st.stop()

if metric_response["count"] >= METRICS_LIMIT:
    st.warning(
        f"Showing the first {METRICS_LIMIT:,} records. "
        "Narrow the date range or select a station."
    )


# ============================================================
# DATA PREPARATION
# ============================================================

frame = pd.DataFrame(metrics)

frame["bucket_start"] = pd.to_datetime(
    frame["bucket_start"],
    utc=True,
)

frame["station_name"] = frame["station_name"].fillna("Unnamed station")

total_pickups = int(frame["pickup_count"].sum())
total_returns = int(frame["return_count"].sum())
total_net_flow = int(frame["net_flow"].sum())
unique_stations = frame["station_id"].nunique()


# ============================================================
# ACTIVE FILTER SUMMARY
# ============================================================

st.caption(
    f"{start_date} — {end_date} UTC"
    f"     ·     {selected_station_label}"
    f"     ·     {len(frame):,} records"
)


# ============================================================
# KPI CARDS
# ============================================================

st.markdown(
    '<div class="section-heading">Performance Overview</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-caption">'
    "A summary of bike-sharing activity during the selected period."
    "</div>",
    unsafe_allow_html=True,
)

kpi1, kpi2, kpi3, kpi4 = st.columns(4)

with kpi1:
    st.metric(
        label="Total Pickups",
        value=f"{total_pickups:,}",
    )

with kpi2:
    st.metric(
        label="Total Returns",
        value=f"{total_returns:,}",
    )

with kpi3:
    st.metric(
        label="Net Station Flow",
        value=f"{total_net_flow:+,}",
    )

with kpi4:
    st.metric(
        label="Active Stations",
        value=f"{unique_stations:,}",
    )


# ============================================================
# ACTIVITY CHART AND INSIGHTS
# ============================================================

st.markdown(
    '<div class="section-heading">Activity Trends</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-caption">'
    "Hourly pickups and returns across the selected stations."
    "</div>",
    unsafe_allow_html=True,
)

chart_column, insights_column = st.columns(
    [2.1, 1],
    gap="medium",
)

with chart_column:
    with st.container(border=True):
        st.markdown("**Hourly Activity**")

        chart = (
            frame.groupby("bucket_start")[["pickup_count", "return_count"]]
            .sum()
            .sort_index()
        )

        chart = chart.rename(
            columns={
                "pickup_count": "Pickups",
                "return_count": "Returns",
            }
        )

        st.line_chart(
            chart,
            height=340,
            color=["#5FAF9B", "#A3ADA6"],
        )

        st.caption("Teal represents pickups. Grey represents returns.")


with insights_column:
    with st.container(border=True):
        st.markdown("**Activity Summary**")

        st.metric(
            "Records Analyzed",
            f"{len(frame):,}",
        )

        st.metric(
            "Stations Represented",
            f"{unique_stations:,}",
        )

        station_activity = (
            frame.groupby("station_name")["pickup_count"]
            .sum()
            .sort_values(ascending=False)
        )

        if not station_activity.empty:
            busiest_station = station_activity.index[0]
            busiest_count = int(station_activity.iloc[0])

            st.markdown("**Highest Pickup Activity**")
            st.write(busiest_station)
            st.caption(f"{busiest_count:,} pickups")


# ============================================================
# ACTIVITY TABLE
# ============================================================

st.markdown(
    '<div class="section-heading">Station Activity Records</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-caption">'
    "Detailed hourly station metrics for the selected period."
    "</div>",
    unsafe_allow_html=True,
)

display_columns = [
    "bucket_start",
    "station_id",
    "station_name",
    "pickup_count",
    "return_count",
    "net_flow",
]

display_frame = frame[display_columns].copy()

display_frame["bucket_start"] = display_frame["bucket_start"].dt.strftime(
    "%Y-%m-%d %H:%M UTC"
)

with st.container(border=True):

    st.dataframe(
        display_frame,
        use_container_width=True,
        hide_index=True,
        height=420,
        column_config={
            "bucket_start": st.column_config.TextColumn(
                "Hour (UTC)",
            ),
            "station_id": st.column_config.TextColumn(
                "Station ID",
            ),
            "station_name": st.column_config.TextColumn(
                "Station Name",
            ),
            "pickup_count": st.column_config.NumberColumn(
                "Pickups",
                format="%d",
            ),
            "return_count": st.column_config.NumberColumn(
                "Returns",
                format="%d",
            ),
            "net_flow": st.column_config.NumberColumn(
                "Net Flow",
                format="%+d",
            ),
        },
    )

    st.download_button(
        "Download CSV",
        data=frame[display_columns].to_csv(index=False).encode("utf-8"),
        file_name="bikeflow_station_activity.csv",
        mime="text/csv",
    )


# ============================================================
# REDISTRIBUTION RECOMMENDATIONS
# ============================================================

st.markdown(
    '<div class="section-heading">Redistribution Recommendations</div>',
    unsafe_allow_html=True,
)

st.markdown(
    '<div class="section-caption">'
    "The Recommendation Agent analyzes station demand and generates "
    "suggestions for redistributing bikes between stations."
    "</div>",
    unsafe_allow_html=True,
)

if "show_recommendations" not in st.session_state:
    st.session_state.show_recommendations = False

with st.container(border=True):
    recommendation_date = st.date_input(
        "Recommendation date (UTC)",
        value=end_date,
        min_value=start_available,
        max_value=end_available,
        key="recommendation_target_date",
    )
    if st.button(
        "Generate recommendations for this date",
        key="generate_recommendations",
        type="primary",
    ):
        try:
            workflow = post_api_data(
                "/workflows", {"target_date": recommendation_date.isoformat()}
            )
            st.session_state.workflow_execution_id = workflow["execution_id"]
            st.session_state.show_recommendations = True
            st.rerun()
        except requests.RequestException as exc:
            st.error(f"Unable to start recommendation workflow: {exc}")

workflow_status = None
execution_id = st.session_state.get("workflow_execution_id")
if execution_id:
    try:
        workflow_status = get_api_data(f"/workflows/{execution_id}")
        st.caption(
            f"Workflow {execution_id} — {workflow_status['status']} "
            f"(attempt {workflow_status['attempts']})"
        )
        if workflow_status["status"] == "queued":
            st.info("Workflow queued; waiting for the coordinator to start it.")
            if workflow_status.get("error_message"):
                st.warning(workflow_status["error_message"])
        elif workflow_status["status"] == "running":
            st.info("The workflow is running. Refresh to check for results.")
        elif workflow_status["status"] == "failed":
            st.error(workflow_status.get("error_message") or "Workflow failed.")
            if st.button("Retry failed workflow", key="retry_workflow"):
                try:
                    post_api_data(f"/workflows/{execution_id}/retry", {})
                    st.rerun()
                except requests.RequestException as exc:
                    st.error(f"Unable to retry workflow: {exc}")
        elif workflow_status["status"] == "completed":
            recommendation_result = (workflow_status.get("result_summary") or {}).get(
                "recommendation_result"
            ) or {}
            snapshot_time = recommendation_result.get("snapshot_time")
            st.success(
                "Workflow completed. Recommendations below are for "
                f"{workflow_status['target_date']}"
                + (f" at {snapshot_time} UTC." if snapshot_time else ".")
            )
        if st.button("Refresh workflow status", key="refresh_workflow_status"):
            st.rerun()
    except requests.RequestException as exc:
        st.error(f"Unable to load workflow status: {exc}")

button_color = "#82B8A5" if st.session_state.show_recommendations else "#6C9BD2"

st.markdown(
    f"""
    <style>
    div.st-key-view_recommendations button {{
        background-color: {button_color} !important;
        border-color: {button_color} !important;
        color: #101824 !important;
    }}
    </style>
    """,
    unsafe_allow_html=True,
)

if st.button(
    "View Calculated Recommendations",
    key="view_recommendations",
    type="primary",
    use_container_width=False,
):
    st.session_state.show_recommendations = True
    st.rerun()

if not st.session_state.show_recommendations:
    st.info(
        "Click the button above to view the latest calculated "
        "bike redistribution recommendations."
    )

# Fetch and display recommendations only after button click
if st.session_state.show_recommendations:
    try:
        if workflow_status and workflow_status["status"] in {"queued", "running"}:
            st.info("Recommendations will appear here when the workflow completes.")
        elif workflow_status and workflow_status["status"] == "failed":
            pass
        else:
            recommendation_params = {"limit": 1000}
            if workflow_status and workflow_status["status"] == "completed":
                recommendation_params["execution_id"] = execution_id
            with st.spinner("Loading redistribution recommendations..."):
                recommendation_response = get_api_data(
                    "/recommendations",
                    recommendation_params,
                )

            recommendations = recommendation_response["items"]
            recommendation_frame = pd.DataFrame(recommendations)

            if recommendation_frame.empty:
                st.info("No redistribution recommendations are available for this run.")
            else:
                if any(
                    (recommendation.get("evidence") or {}).get("signal_basis")
                    == "historical_flow_only"
                    for recommendation in recommendations
                ):
                    st.warning(
                        "Lower-confidence recommendations use historical flow only. "
                        "Live bike and dock availability has not been verified."
                    )

                priority_counts = (
                    recommendation_frame["priority"].value_counts().to_dict()
                )
                total_recommendations = len(recommendation_frame)
                rec_kpi1, rec_kpi2, rec_kpi3, rec_kpi4 = st.columns(4)
                for column, label, priority in zip(
                    (rec_kpi1, rec_kpi2, rec_kpi3, rec_kpi4),
                    (
                        "Total Recommendations",
                        "Critical Priority",
                        "High Priority",
                        "Medium Priority",
                    ),
                    (None, "critical", "high", "medium"),
                ):
                    with column:
                        st.metric(
                            label,
                            (
                                total_recommendations
                                if priority is None
                                else priority_counts.get(priority, 0)
                            ),
                        )

                st.markdown("**Filter Recommendations**")
                filter_col1, filter_col2 = st.columns(2)
                with filter_col1:
                    selected_priority = st.selectbox(
                        "Priority",
                        ["All priorities", "critical", "high", "medium", "low"],
                        key="recommendation_priority_filter",
                    )
                with filter_col2:
                    selected_status = st.selectbox(
                        "Status",
                        [
                            "All statuses",
                            "pending",
                            "accepted",
                            "rejected",
                            "completed",
                        ],
                        key="recommendation_status_filter",
                    )
                filtered_recommendations = recommendation_frame.copy()
                if selected_priority != "All priorities":
                    filtered_recommendations = filtered_recommendations[
                        filtered_recommendations["priority"] == selected_priority
                    ]

                if selected_status != "All statuses":
                    filtered_recommendations = filtered_recommendations[
                        filtered_recommendations["status"] == selected_status
                    ]
                st.caption(
                    f"Showing {len(filtered_recommendations):,} of "
                    f"{total_recommendations:,} recommendations"
                )
                if filtered_recommendations.empty:
                    st.info("No recommendations match the selected filters.")
                else:
                    display_recommendations = filtered_recommendations[
                        [
                            "source_station_name",
                            "source_station_id",
                            "target_station_name",
                            "target_station_id",
                            "suggested_bike_count",
                            "priority_score",
                            "priority",
                            "status",
                            "explanation",
                        ]
                    ].copy()
                    display_recommendations = display_recommendations.rename(
                        columns={
                            "source_station_name": "Source Station",
                            "source_station_id": "Source ID",
                            "target_station_name": "Target Station",
                            "target_station_id": "Target ID",
                            "suggested_bike_count": "Bikes to Move",
                            "priority_score": "Priority Score",
                            "priority": "Priority",
                            "status": "Status",
                            "explanation": "Explanation",
                        }
                    )
                    display_recommendations["Source Station"] = display_recommendations[
                        "Source Station"
                    ].fillna("Unknown")
                    display_recommendations["Target Station"] = display_recommendations[
                        "Target Station"
                    ].fillna("Unknown")
                    with st.container(border=True):
                        st.dataframe(
                            display_recommendations,
                            use_container_width=True,
                            hide_index=True,
                            height=420,
                            column_config={
                                "Bikes to Move": st.column_config.NumberColumn(
                                    format="%d",
                                ),
                                "Priority Score": st.column_config.NumberColumn(
                                    format="%.1f",
                                ),
                                "Explanation": st.column_config.TextColumn(
                                    width="large",
                                ),
                            },
                        )
                        st.download_button(
                            "Download Recommendations CSV",
                            data=display_recommendations.to_csv(index=False).encode(
                                "utf-8"
                            ),
                            file_name="bikeflow_recommendations.csv",
                            mime="text/csv",
                            key="download_recommendations",
                        )

    except requests.RequestException as exc:
        st.error(f"Unable to load recommendations: {exc}")


# ============================================================
# FOOTER
# ============================================================

st.markdown(
    """
    <div class="footer">
        BIKEFLOW &nbsp; · &nbsp;
        INTELLIGENT BIKE-SHARING MANAGEMENT SYSTEM
    </div>
    """,
    unsafe_allow_html=True,
)
