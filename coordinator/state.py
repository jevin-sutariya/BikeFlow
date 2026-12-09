"""Shared state passed between LangGraph workflow nodes."""

from typing import Any, TypedDict


class BikeFlowState(TypedDict, total=False):
    pipeline_id: str
    requested_at: str
    demand_result: dict[str, Any]
    anomaly_result: dict[str, Any]
    recommendation_result: dict[str, Any]
    pipeline_status: str
    pipeline_error: str
