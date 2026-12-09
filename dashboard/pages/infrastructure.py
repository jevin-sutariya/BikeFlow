"""Admin infrastructure view based on actual service probes."""

import pandas as pd
import streamlit as st

from dashboard.api_client import get_api_client


def render() -> None:
    st.title("Distributed System / Infrastructure")
    st.caption(
        "Service probes report connectivity, not Docker container or replica health. "
        "No Docker socket or container metrics collector is configured."
    )
    health = get_api_client().get_services_health()
    if health is None:
        return

    st.subheader("Infrastructure summary")
    columns = st.columns(4)
    for column, label in zip(
        columns,
        ["Configured services", "Running containers", "Stopped containers", "Unhealthy containers"],
    ):
        column.metric(label, "N/A")
    st.caption(
        "Docker inventory, network status, replicas, CPU, and memory are unavailable "
        "without a separately configured monitoring source."
    )

    st.subheader("Observed service probes")
    rows = [
        {
            "Service": item["name"],
            "Probe status": item["status"],
            "Last checked (UTC)": item["checked_at"],
            "Container": "N/A",
            "Replicas": "N/A",
            "CPU": "N/A",
            "Memory": "N/A",
            "Port": "N/A",
        }
        for item in health["services"].values()
    ]
    st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
    st.info(
        "Worker, Spark, Docker network, and dashboard container state are not "
        "measured by these probes. A successful response proves only that the API "
        "served this request; it does not prove container health."
    )
    st.subheader("Logical communication")
    st.code(
        "GBFS --HTTPS--> API <--HTTP--> Dashboard\n"
        "API --SQL--> PostgreSQL\n"
        "API --Kafka request--> Worker --SQL--> PostgreSQL\n"
        "Worker: LangGraph -> Demand -> Anomaly -> Recommendation\n"
        "Historical files -> Spark local batch -> Parquet -> PostgreSQL loader",
        language=None,
    )
    st.caption(
        "This is the configured application flow, not a live container diagram. "
        "The three agents are logical worker components, not separate containers."
    )
