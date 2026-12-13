"""Typed state for one BikeFlow agent pipeline execution."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, TypedDict


class BikeFlowState(TypedDict, total=False):
    pipeline_id: str
    requested_at: str
    target_date: date
    pipeline_status: Literal["running", "completed", "failed"]
    pipeline_error: str
    failed_stage: str
    demand_result: dict[str, Any]
    anomaly_result: dict[str, Any]
    recommendation_result: dict[str, Any]
