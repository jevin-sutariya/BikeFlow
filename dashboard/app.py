import os
from datetime import date, timedelta
from typing import Any, Dict, List, Optional

import pandas as pd
import requests
import streamlit as st

API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
REQUEST_TIMEOUT_SECONDS = 10
METRICS_LIMIT = 10000

st.set_page_config(page_title="BikeFlow", page_icon="🚲", layout="wide")
st.title("BikeFlow station activity")
st.caption("Explore historical hourly pickups, returns, and net station flow.")


def get_api_data(path: str, params: Optional[dict] = None) -> Any:
    response = requests.get(
        f"{API_BASE_URL}{path}",
        params=params,
        timeout=REQUEST_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return response.json()


try:
    station_response = get_api_data("/stations", {"limit": 10000})
    date_range = get_api_data("/metrics/date-range")
except requests.RequestException as exc:
    st.error(f"Could not load filter options from the BikeFlow API: {exc}")
    st.stop()

stations: List[Dict[str, Any]] = station_response["items"]
start_available = date.fromisoformat(date_range["start_date"]) if date_range["start_date"] else None
end_available = date.fromisoformat(date_range["end_date"]) if date_range["end_date"] else None

if start_available and end_available:
    default_end = end_available
    default_start = max(start_available, default_end - timedelta(days=6))
else:
    default_end = date.today()
    default_start = default_end - timedelta(days=6)

station_labels = {"All stations": None}
for station in stations:
    name = station["station_name"] or "Unnamed station"
    station_labels[f"{name} ({station['station_id']})"] = station["station_id"]

with st.form("filters"):
    selected_dates = st.date_input(
        "Date range (UTC)",
        value=(default_start, default_end),
        min_value=start_available,
        max_value=end_available,
    )
    selected_station_label = st.selectbox("Station", list(station_labels))
    submitted = st.form_submit_button("Load activity")

if not submitted:
    if start_available is None:
        st.info("No hourly metrics are stored yet. The page is ready; load station metrics to see results.")
    else:
        st.info("Choose a date range and station, then select **Load activity**.")
    st.stop()

if not isinstance(selected_dates, tuple) or len(selected_dates) != 2:
    st.warning("Select both a start date and an end date.")
    st.stop()

start_date, end_date = selected_dates
if start_date > end_date:
    st.warning("The start date must be on or before the end date.")
    st.stop()

params = {
    "start_date": start_date.isoformat(),
    "end_date": end_date.isoformat(),
    "limit": METRICS_LIMIT,
}
selected_station_id = station_labels[selected_station_label]
if selected_station_id is not None:
    params["station_id"] = selected_station_id

try:
    metric_response = get_api_data("/metrics", params)
except requests.RequestException as exc:
    st.error(f"Could not load station metrics from the BikeFlow API: {exc}")
    st.stop()

metrics = metric_response["items"]
if not metrics:
    st.info("No hourly metrics matched these filters.")
    st.stop()

if metric_response["count"] >= METRICS_LIMIT:
    st.warning(
        f"Showing the first {METRICS_LIMIT:,} rows. Narrow the date range or select one station for a complete result."
    )

frame = pd.DataFrame(metrics)
frame["bucket_start"] = pd.to_datetime(frame["bucket_start"], utc=True)
total_pickups = int(frame["pickup_count"].sum())
total_returns = int(frame["return_count"].sum())
total_net_flow = int(frame["net_flow"].sum())

summary_columns = st.columns(3)
summary_columns[0].metric("Pickups", f"{total_pickups:,}")
summary_columns[1].metric("Returns", f"{total_returns:,}")
summary_columns[2].metric("Net flow", f"{total_net_flow:,}")

st.subheader("Hourly activity")
chart = (
    frame.groupby("bucket_start")[["pickup_count", "return_count"]]
    .sum()
    .sort_index()
)
st.line_chart(chart)

st.subheader("Metric records")
st.dataframe(
    frame[
        [
            "bucket_start",
            "station_id",
            "station_name",
            "pickup_count",
            "return_count",
            "net_flow",
        ]
    ],
    use_container_width=True,
    hide_index=True,
)