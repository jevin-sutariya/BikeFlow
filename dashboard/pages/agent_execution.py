"""Controls and status monitoring for asynchronous agent executions."""

import pandas as pd
import streamlit as st

from dashboard.api_client import get_api_client
from dashboard.components import render_status_badge


EXECUTION_LABELS = {
    "demand": "Demand Analysis",
    "anomaly": "Anomaly Detection",
    "recommendation": "Recommendation Generation",
    "workflow": "Complete Workflow",
}


def render() -> None:
    client = get_api_client()
    st.title("Agent Execution")
    st.caption(
        "Requests are queued through FastAPI and Kafka. The LangGraph worker "
        "runs them asynchronously; this page shows persisted execution results."
    )

    selected_type = st.selectbox(
        "Execution type",
        options=list(EXECUTION_LABELS),
        format_func=lambda value: EXECUTION_LABELS[value],
    )
    confirmed = st.checkbox(
        "I understand this runs an agent against the current BikeFlow database."
    )
    if st.button(
        "Queue execution",
        type="primary",
        disabled=not confirmed,
    ):
        execution = client.start_agent_execution(selected_type)
        if execution:
            st.session_state["selected_execution_id"] = execution["execution_id"]
            st.success(
                f"Queued {EXECUTION_LABELS[selected_type]} "
                f"({execution['execution_id']})."
            )

    if st.button("Refresh execution status"):
        st.rerun()

    executions = client.get_agent_executions(limit=50)
    if executions is None:
        return
    if not executions:
        st.info("No agent execution history is recorded.")
        return

    table = [
        {
            "Execution ID": item["execution_id"],
            "Type": EXECUTION_LABELS.get(item["execution_type"], item["execution_type"]),
            "Status": item["status"],
            "Queued": item["requested_at"],
            "Started": item.get("started_at") or "N/A",
            "Completed": item.get("completed_at") or "N/A",
            "Duration (s)": (
                round(item["duration_seconds"], 1)
                if item.get("duration_seconds") is not None
                else "N/A"
            ),
        }
        for item in executions
    ]
    st.dataframe(pd.DataFrame(table), use_container_width=True, hide_index=True)

    execution_ids = [item["execution_id"] for item in executions]
    current_id = st.session_state.get("selected_execution_id")
    selected_id = st.selectbox(
        "Execution details",
        options=execution_ids,
        index=execution_ids.index(current_id) if current_id in execution_ids else 0,
    )
    st.session_state["selected_execution_id"] = selected_id
    detail = client.get_agent_execution(selected_id)
    if not detail:
        return

    st.subheader(EXECUTION_LABELS.get(detail["execution_type"], "Execution"))
    st.write(f"Status: {render_status_badge(detail['status'])}")
    st.code(detail["execution_id"], language=None)
    st.write(f"Queued: {detail['requested_at']}")
    st.write(f"Started: {detail.get('started_at') or 'N/A'}")
    st.write(f"Completed: {detail.get('completed_at') or 'N/A'}")
    st.write(
        "Duration: "
        + (
            f"{detail['duration_seconds']:.1f} seconds"
            if detail.get("duration_seconds") is not None
            else "N/A"
        )
    )
    if detail.get("error_message"):
        st.error(detail["error_message"])

    result = detail.get("result_summary")
    if result:
        if detail["execution_type"] == "workflow":
            st.markdown("### Workflow stages")
            for stage in ("demand_result", "anomaly_result", "recommendation_result"):
                result_stage = result.get(stage)
                if result_stage:
                    st.write(
                        f"{EXECUTION_LABELS.get(stage.removesuffix('_result'), stage)}: "
                        f"{render_status_badge('completed')}"
                    )
                    st.json(result_stage)
        else:
            st.markdown("### Actual result")
            st.json(result)
    elif detail["status"] in {"queued", "running"}:
        st.info("The worker has not persisted a result yet. Refresh to check again.")

    if detail["status"] == "failed":
        if st.button("Retry failed execution"):
            retried = client.retry_agent_execution(detail["execution_id"])
            if retried:
                st.session_state["selected_execution_id"] = retried["execution_id"]
                st.success(f"Retry queued as {retried['execution_id']}.")
                st.rerun()
