"""BikeFlow Analytics and Distributed Systems Dashboard.

Responsible for:
1. Displaying historical station activity.
2. Visualizing bike redistribution recommendations.
3. Monitoring Kafka brokers, topics and partitions.
4. Displaying consumer groups, offsets and lag.
5. Tracking workflow and agent execution events.
"""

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

# ============================================================
# KAFKA MONITORING
# ============================================================


# Refreshes Kafka monitoring every five seconds
@st.fragment(run_every="5s")
def render_kafka_monitoring():
    # Displays the monitoring page heading
    st.markdown(
        '<div class="page-heading">'
        "Kafka & Distributed Systems Monitoring"
        "</div>",
        unsafe_allow_html=True,
    )

    st.markdown(
        '<div class="page-subtitle">'
        "Monitor Kafka infrastructure, consumer recovery, "
        "partition distribution and agent communication."
        "</div>",
        unsafe_allow_html=True,
    )

    # Provides manual refresh control
    refresh_col, note_col = st.columns([1, 3])

    with refresh_col:
        st.button(
            "Refresh Kafka Monitoring",
            key="refresh_kafka",
            type="primary",
        )

    with note_col:
       st.caption(
            "Monitoring information is retrieved directly "
            "from Kafka through the BikeFlow API. "
            "Automatically refreshes every 5 seconds."
        )

    # Retrieves broker availability
    try:
        status = get_api_data("/kafka/status")

    except requests.RequestException as exc:
        st.error(f"Unable to connect to the BikeFlow API: {exc}")
        return

    # Displays broker availability independently
    if status["status"] != "online":
        st.error("Kafka broker is currently unavailable.")

        st.caption(
            "Historical station activity and stored recommendations "
            "remain accessible through PostgreSQL if the database "
            "and API are available."
        )

        st.caption(
            f"Last checked: {status.get('checked_at', 'Unknown')}"
        )

        return

    st.success("Kafka broker is online.")

    # Retrieves monitoring information
    monitoring_data = {}

    endpoints = {
        "topics": "/kafka/topics",
        "groups": "/kafka/consumer-groups",
        "events": "/kafka/events",
    }

    with st.spinner("Retrieving Kafka monitoring information..."):
        for name, endpoint in endpoints.items():
            try:
                params = {"limit": 50} if name == "events" else None

                monitoring_data[name] = get_api_data(
                    endpoint,
                    params,
                )

            except requests.RequestException:
                monitoring_data[name] = None

                st.warning(
                    f"Kafka {name} information is unavailable."
                )

    topics = monitoring_data["topics"]
    groups = monitoring_data["groups"]
    events = monitoring_data["events"]

    # Calculates the number of active consumers
    active_consumers = (
        sum(
            group["active_consumers"]
            for group in groups["items"]
        )
        if groups is not None
        else "Unavailable"
    )

    # ========================================================
    # INFRASTRUCTURE OVERVIEW
    # ========================================================

    st.markdown(
        '<div class="section-heading">'
        "Kafka Infrastructure Overview"
        "</div>",
        unsafe_allow_html=True,
    )

    kpi1, kpi2, kpi3 = st.columns(3)

    with kpi1:
        st.metric("Broker Status", "Online")

    with kpi2:
        st.metric(
            "Active Brokers",
            status.get("broker_count", "Unknown"),
        )

    with kpi3:
        st.metric(
            "Kafka Topics",
            status.get("topic_count", "Unknown"),
        )

    kpi4, kpi5, kpi6 = st.columns(3)

    with kpi4:
        st.metric(
            "Total Partitions",
            topics["total_partitions"]
            if topics is not None
            else "Unavailable",
        )

    with kpi5:
        st.metric(
            "Consumer Groups",
            groups["count"]
            if groups is not None
            else "Unavailable",
        )

    with kpi6:
        st.metric(
            "Active Consumers",
            active_consumers,
        )

    with st.expander("Kafka Cluster Information"):
        st.write(
            "Cluster ID:",
            status.get("cluster_id"),
        )

        st.write(
            "Bootstrap Servers:",
            status.get("bootstrap_servers"),
        )

        st.write(
            "Last Checked:",
            status.get("checked_at"),
        )

    # ========================================================
    # MONITORING TABS
    # ========================================================

    topic_tab, consumer_tab, recovery_tab, workflow_tab = st.tabs(
        [
            "Topics & Partitions",
            "Consumer Groups",
            "Offsets & Recovery",
            "Workflow Events",
        ]
    )

    # ========================================================
    # TOPICS AND PARTITIONS
    # ========================================================

    with topic_tab:

        st.markdown("### Kafka Topics")

        st.caption(
            "Displays topic configuration, partition leaders "
            "and replication information."
        )

        if topics is None:
            st.warning("Topic information is unavailable.")

        elif not topics["items"]:
            st.info("No BikeFlow topics were found.")

        else:
            topic_rows = []

            # Prepares the topic overview
            for topic in topics["items"]:
                topic_rows.append({
                    "Topic": topic["topic"],
                    "Partitions": topic["partition_count"],
                })

            topic_frame = pd.DataFrame(topic_rows)

            st.dataframe(
                topic_frame,
                use_container_width=True,
                hide_index=True,
            )

            # Visualizes partition distribution
            st.markdown("**Partitions per Topic**")

            st.bar_chart(
                topic_frame.set_index("Topic")["Partitions"],
                color="#6C9BD2",
            )

            selected_topic = st.selectbox(
                "Inspect Kafka Topic",
                [
                    topic["topic"]
                    for topic in topics["items"]
                ],
                key="kafka_topic_selector",
            )

            topic_details = next(
                topic
                for topic in topics["items"]
                if topic["topic"] == selected_topic
            )

            partition_rows = []

            # Prepares partition and replication details
            for partition in topic_details["partitions"]:
                partition_rows.append({
                    "Partition": partition["partition"],
                    "Leader": partition["leader"],
                    "Replicas": ", ".join(
                        map(str, partition["replicas"])
                    ),
                    "In-Sync Replicas": ", ".join(
                        map(str, partition["in_sync_replicas"])
                    ),
                    "Replication Factor": partition[
                        "replication_factor"
                    ],
                    "Offline Replicas": ", ".join(
                        map(str, partition["offline_replicas"])
                    ),
                    "Status": (
                        "Healthy"
                        if partition["error_code"] == 0
                        and partition["leader"] >= 0
                        and not partition["offline_replicas"]
                        and len(partition["in_sync_replicas"])
                        == partition["replication_factor"]
                        else "Check Required"
                    ),
                })

            st.markdown("**Partition Details**")

            st.dataframe(
                pd.DataFrame(partition_rows),
                use_container_width=True,
                hide_index=True,
            )

            if any(
                partition["replication_factor"] == 1
                for partition in topic_details["partitions"]
            ):
                st.info(
                    "This topic uses a replication factor of 1. "
                    "Messages can persist across broker restarts, "
                    "but broker-level high availability is not provided."
                )

    # ========================================================
    # CONSUMER GROUPS
    # ========================================================

    with consumer_tab:

        st.markdown("### Consumer Group Monitoring")

        st.caption(
            "Displays consumer membership and partition assignments "
            "used to distribute Kafka workloads."
        )

        if groups is None:
            st.warning("Consumer group information is unavailable.")

        elif not groups["items"]:
            st.info("No BikeFlow consumer groups were found.")

        else:
            group_rows = []

            # Prepares consumer group statistics
            for group in groups["items"]:
                group_rows.append({
                    "Consumer Group": group["group_id"],
                    "State": group["state"],
                    "Active Consumers": group["active_consumers"],
                    "Assigned Partitions": group[
                        "assigned_partition_count"
                    ],
                    "Total Partitions": group["total_partitions"],
                    "Known Lag": group["known_lag"],
                    "Unknown Lag Partitions": group[
                        "unknown_lag_partitions"
                    ],
                })

            st.dataframe(
                pd.DataFrame(group_rows),
                use_container_width=True,
                hide_index=True,
            )

            selected_group = st.selectbox(
                "Inspect Consumer Group",
                [
                    group["group_id"]
                    for group in groups["items"]
                ],
                key="kafka_consumer_selector",
            )

            group_details = next(
                group
                for group in groups["items"]
                if group["group_id"] == selected_group
            )

            group_kpi1, group_kpi2, group_kpi3 = st.columns(3)

            with group_kpi1:
                st.metric(
                    "Group State",
                    group_details["state"],
                )

            with group_kpi2:
                st.metric(
                    "Active Consumers",
                    group_details["active_consumers"],
                )

            with group_kpi3:
                st.metric(
                    "Assigned Partitions",
                    group_details["assigned_partition_count"],
                )

            # Displays active consumer membership
            if not group_details["members"]:
                st.info(
                    "This consumer group currently has no active "
                    "members. Its committed offsets remain stored "
                    "in Kafka while retained by the broker."
                )

            else:
                member_rows = []
                assignment_rows = []

                for member in group_details["members"]:

                    member_rows.append({
                        "Member ID": member["member_id"],
                        "Client ID": member["client_id"],
                        "Client Host": member["client_host"],
                        "Assigned Partitions": member[
                            "partition_count"
                        ],
                    })

                    # Collects each consumer's assigned partitions
                    for assignment in member["assignments"]:
                        assignment_rows.append({
                            "Consumer": member["member_id"],
                            "Topic": assignment["topic"],
                            "Partition": assignment["partition"],
                        })

                st.markdown("**Active Consumer Members**")

                st.dataframe(
                    pd.DataFrame(member_rows),
                    use_container_width=True,
                    hide_index=True,
                )

                member_frame = pd.DataFrame(member_rows)

                st.markdown("**Consumer Workload Distribution**")

                st.bar_chart(
                    member_frame.set_index(
                        "Member ID"
                    )["Assigned Partitions"],
                    color="#82B8A5",
                )

                if assignment_rows:
                    st.markdown("**Partition Assignments**")

                    st.dataframe(
                        pd.DataFrame(assignment_rows),
                        use_container_width=True,
                        hide_index=True,
                    )

    # ========================================================
    # OFFSETS AND FAULT TOLERANCE
    # ========================================================

    with recovery_tab:

        st.markdown("### Consumer Offsets & Recovery")

        st.caption(
            "Monitor committed offsets and pending offset ranges "
            "to observe consumer recovery."
        )

        if groups is None:
            st.warning("Consumer offset information is unavailable.")

        elif not groups["items"]:
            st.info("No consumer groups are available.")

        else:
            recovery_group = st.selectbox(
                "Select Consumer Group",
                [
                    group["group_id"]
                    for group in groups["items"]
                ],
                key="kafka_recovery_selector",
            )

            recovery_details = next(
                group
                for group in groups["items"]
                if group["group_id"] == recovery_group
            )

            recovery_kpi1, recovery_kpi2, recovery_kpi3 = (
                st.columns(3)
            )

            with recovery_kpi1:
                st.metric(
                    "Known Consumer Lag",
                    recovery_details["known_lag"],
                )

            with recovery_kpi2:
                st.metric(
                    "Unknown Lag Partitions",
                    recovery_details["unknown_lag_partitions"],
                )

            with recovery_kpi3:
                st.metric(
                    "Active Consumers",
                    recovery_details["active_consumers"],
                )

            if recovery_details["known_lag"] > 0:
                st.warning(
                    "Consumer lag detected. Some committed offsets "
                    "are behind the latest partition offsets."
                )

            elif recovery_details["unknown_lag_partitions"] > 0:
                st.info(
                    "Known lag is zero. Some partitions do not have "
                    "valid committed offsets, so their lag is unknown."
                )

            else:
                st.success(
                    "All monitored committed offsets are caught up."
                )

            offset_rows = []

            # Prepares committed and latest offset information
            for partition in recovery_details["partitions"]:
                offset_rows.append({
                    "Topic": partition["topic"],
                    "Partition": partition["partition"],
                    "Beginning Offset": partition[
                        "beginning_offset"
                    ],
                    "Committed Offset": partition[
                        "current_offset"
                    ],
                    "Log-End Offset": partition["end_offset"],
                    "Lag": partition["lag"],
                    "Assigned": partition["assigned"],
                })

            if offset_rows:
                offset_frame = pd.DataFrame(offset_rows)

                # Preserves unknown offsets as missing values
                for column in [
                    "Beginning Offset",
                    "Committed Offset",
                    "Log-End Offset",
                    "Lag",
                ]:
                    offset_frame[column] = (
                        offset_frame[column].astype("Int64")
                    )

                st.markdown("**Partition Offset Details**")

                st.dataframe(
                    offset_frame,
                    use_container_width=True,
                    hide_index=True,
                )

                # Visualizes partitions with known lag
                lag_frame = offset_frame[
                    offset_frame["Lag"].notna()
                ].copy()

                if not lag_frame.empty:
                    lag_frame["Topic Partition"] = (
                        lag_frame["Topic"]
                        + " / P"
                        + lag_frame["Partition"].astype(str)
                    )

                    st.markdown("**Committed vs Log-End Offsets**")

                    st.bar_chart(
                        lag_frame.set_index("Topic Partition")[
                            [
                                "Committed Offset",
                                "Log-End Offset",
                            ]
                        ],
                        color=["#82B8A5", "#6C9BD2"],
                        stack=False,
                    )

                    st.markdown("**Consumer Lag per Partition**")

                    st.bar_chart(
                        lag_frame.set_index(
                            "Topic Partition"
                        )["Lag"],
                        color="#D99595",
                    )

            else:
                st.info(
                    "No partition offset information is available."
                )

            with st.expander("Recovery Information"):
                st.markdown(
                    """
                    **Beginning Offset:** Earliest retained offset.

                    **Committed Offset:** Next offset recorded for
                    the consumer group.

                    **Log-End Offset:** Next offset at the end
                    of the partition.

                    **Consumer Lag:** Log-end offset minus committed
                    offset, when both are valid.

                    **Recovery:** A restarted consumer can resume
                    from its previously committed offset.

                    Missing committed offsets are displayed as
                    unknown rather than zero.
                    """
                )

    # ========================================================
    # WORKFLOW AND AGENT EVENTS
    # ========================================================

    with workflow_tab:

        st.markdown("### Workflow Execution History")

        st.caption(
            "Displays historical agent and pipeline events "
            "retrieved directly from Kafka."
        )

        if events is None:
            st.warning("Workflow event information is unavailable.")

        else:
            if events.get("partial"):
                st.warning(
                    "Only part of the requested Kafka event "
                    "snapshot could be retrieved."
                )

            # Controls visibility of known synthetic test events
            show_test_events = st.checkbox(
                "Include synthetic test events",
                value=False,
                key="kafka_show_test_events",
            )

            event_items = []

            for item in events["items"]:
                payload = item.get("event")

                if not isinstance(payload, dict):
                    continue

                pipeline_id = payload.get("pipeline_id") or ""

                if (
                    not show_test_events
                    and pipeline_id.startswith("test-")
                ):
                    continue

                event_items.append(item)

            # Retrieves pipeline identifiers
            pipeline_ids = list(dict.fromkeys(
                item["event"]["pipeline_id"]
                for item in event_items
                if item["event"].get("pipeline_id")
            ))

            if not pipeline_ids:
                st.info("No workflow events are currently available.")

            else:
                selected_pipeline = st.selectbox(
                    "Select Pipeline Execution",
                    pipeline_ids,
                    key="kafka_pipeline_selector",
                )

                pipeline_events = [
                    item
                    for item in event_items
                    if item["event"].get("pipeline_id")
                    == selected_pipeline
                ]

                # Orders events chronologically
                pipeline_events.sort(
                    key=lambda item: (
                        item.get("timestamp") or "",
                        item["partition"],
                        item["offset"],
                    )
                )

                pipeline_status = "Unknown"
                stage_events = {}

                # Derives execution status from available events
                for item in pipeline_events:
                    payload = item["event"]
                    event_type = payload.get("event_type")
                    stage = payload.get("stage")

                    if event_type == "pipeline.started":
                        pipeline_status = "Running"

                    elif event_type == "pipeline.completed":
                        pipeline_status = "Completed"

                    elif event_type == "pipeline.failed":
                        pipeline_status = "Failed"

                    if stage and event_type in {
                        "agent.started",
                        "agent.completed",
                        "agent.failed",
                    }:
                        stage_events[stage] = payload

                workflow_kpi1, workflow_kpi2 = st.columns(2)

                with workflow_kpi1:
                    st.metric(
                        "Pipeline Status",
                        pipeline_status,
                    )

                with workflow_kpi2:
                    st.metric(
                        "Retrieved Workflow Events",
                        len(pipeline_events),
                    )

                st.caption(
                    f"Pipeline ID: {selected_pipeline}"
                )

                st.markdown("**Agent Execution Progress**")

                stages = [
                    ("demand", "Demand Agent"),
                    ("anomaly", "Anomaly Agent"),
                    ("recommendation", "Recommendation Agent"),
                ]

                agent_columns = st.columns(3)

                # Displays the latest observed event for each agent
                for column, (stage, agent_name) in zip(
                    agent_columns,
                    stages,
                ):
                    with column:
                        with st.container(border=True):

                            st.markdown(f"**{agent_name}**")

                            payload = stage_events.get(stage)

                            if payload is None:
                                st.info("No event observed")
                                continue

                            event_type = payload.get("event_type")
                            summary = (
                                payload.get("result_summary") or {}
                            )

                            if event_type == "agent.completed":
                                st.success("Completed")

                            elif event_type == "agent.failed":
                                st.error("Failed")

                            elif event_type == "agent.started":
                                st.info("Started")

                            if stage == "demand":
                                value = summary.get("records_updated")

                                if value is not None:
                                    st.metric(
                                        "Records Updated",
                                        f"{value:,}",
                                    )

                            elif stage == "anomaly":
                                value = summary.get(
                                    "anomalies_detected"
                                )

                                if value is not None:
                                    st.metric(
                                        "Anomalies Detected",
                                        f"{value:,}",
                                    )

                                evaluated = summary.get(
                                    "total_metrics_evaluated"
                                )

                                if evaluated is not None:
                                    st.caption(
                                        f"{evaluated:,} metrics evaluated"
                                    )

                            elif stage == "recommendation":
                                value = summary.get(
                                    "recommendations_created"
                                )

                                if value is not None:
                                    st.metric(
                                        "Recommendations",
                                        f"{value:,}",
                                    )

                # Displays workflow event history
                st.markdown("**Kafka Event Timeline**")

                timeline_rows = []

                for item in pipeline_events:
                    payload = item["event"]

                    timeline_rows.append({
                        "Timestamp (UTC)": item["timestamp"],
                        "Event": payload.get("event_type"),
                        "Agent": payload.get("stage") or "Pipeline",
                        "Topic": item["topic"],
                        "Partition": item["partition"],
                        "Offset": item["offset"],
                    })

                st.dataframe(
                    pd.DataFrame(timeline_rows),
                    use_container_width=True,
                    hide_index=True,
                )

                # Provides access to original Kafka event payloads
                st.markdown("**Kafka Message Details**")

                for item in pipeline_events:
                    payload = item["event"]

                    event_label = (
                        f"{payload.get('event_type', 'Unknown')} | "
                        f"{payload.get('stage') or 'Pipeline'} | "
                        f"P{item['partition']} | "
                        f"Offset {item['offset']}"
                    )

                    with st.expander(event_label):
                        st.json(payload)

                st.download_button(
                    "Download Workflow Events CSV",
                    data=pd.DataFrame(
                        timeline_rows
                    ).to_csv(index=False).encode("utf-8"),
                    file_name="bikeflow_workflow_events.csv",
                    mime="text/csv",
                    key="download_kafka_events",
                )

    # Displays the monitoring page footer
    st.markdown(
        """
        <div class="footer">
            BIKEFLOW &nbsp; · &nbsp;
            DISTRIBUTED SYSTEMS MONITORING
        </div>
        """,
        unsafe_allow_html=True,
    )

# ============================================================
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
    """,
    unsafe_allow_html=True,
)


# ============================================================
# DASHBOARD NAVIGATION
# ============================================================

selected_page = st.radio(
    "Dashboard Navigation",
    [
        "Station Activity",
        "Kafka Monitoring",
    ],
    horizontal=True,
    label_visibility="collapsed",
    key="dashboard_navigation",
)

st.divider()

# Displays Kafka monitoring independently of station filters
if selected_page == "Kafka Monitoring":
    render_kafka_monitoring()
    st.stop()


# Displays the station activity page heading
st.markdown(
    """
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

# ============================================================
# KAFKA STATION ACTIVITY INTEGRATION
# ============================================================

# Publishes historical activity when the filters are applied
if submitted and metrics:

    kafka_payload = {
        "limit": min(len(metrics), 1000),
        "station_id": selected_station_id,
        "start_at": f"{start_date.isoformat()}T00:00:00+00:00",
        "end_at": (
            f"{(end_date + timedelta(days=1)).isoformat()}"
            "T00:00:00+00:00"
        ),
    }

    try:
        with st.spinner("Publishing station activity to Kafka..."):

            kafka_response = requests.post(
                f"{API_BASE_URL}/kafka/station-activity/publish",
                json=kafka_payload,
                timeout=120,
            )

            kafka_response.raise_for_status()

            kafka_result = kafka_response.json()

        # Stores the latest publishing result
        st.session_state.latest_kafka_batch = kafka_result

        st.success(
            f"Kafka: {kafka_result['messages_published']:,} "
            "station activity events published successfully."
        )

    except requests.RequestException as exc:
        st.warning(
            f"Station activity loaded, but Kafka publishing "
            f"could not be confirmed: {exc}"
        )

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
        with st.spinner("Loading redistribution recommendations..."):
            recommendation_response = get_api_data(
                "/recommendations",
                {"limit": 1000},
            )

        recommendations = recommendation_response["items"]
        recommendation_frame = pd.DataFrame(recommendations)

        if recommendation_frame.empty:
            st.info("No redistribution recommendations are currently available.")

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
            # Overall recommendation counts
            priority_counts = recommendation_frame["priority"].value_counts().to_dict()

            total_recommendations = len(recommendation_frame)
            critical_count = priority_counts.get("critical", 0)
            high_count = priority_counts.get("high", 0)
            medium_count = priority_counts.get("medium", 0)
            low_count = priority_counts.get("low", 0)

            rec_kpi1, rec_kpi2, rec_kpi3, rec_kpi4 = st.columns(4)

            with rec_kpi1:
                st.metric(
                    "Total Recommendations",
                    total_recommendations,
                )

            with rec_kpi2:
                st.metric(
                    "Critical Priority",
                    critical_count,
                )

            with rec_kpi3:
                st.metric(
                    "High Priority",
                    high_count,
                )

            with rec_kpi4:
                st.metric(
                    "Medium Priority",
                    medium_count,
                )

            # Recommendation filters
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

            # Prepare recommendation table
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
