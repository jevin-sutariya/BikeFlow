"""Anomalies API routes for BikeFlow.

Endpoints:
  GET  /api/v1/anomalies           - List anomalies
  GET  /api/v1/anomalies/{id}      - Get anomaly details
  PATCH /api/v1/anomalies/{id}/status - Update lifecycle status
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends, Query
from datetime import datetime
from typing import List, Optional, Dict, Any

from database.connection import get_db_connection, DatabaseConnectionError
from api.dependencies import get_current_user, require_role
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/anomalies", tags=["anomalies"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class AnomalyList(BaseModel):
    """Anomaly in list view."""

    anomaly_id: int = Field(..., description="Anomaly ID")
    station_id: str = Field(..., description="Station ID")
    station_name: Optional[str] = Field(None, description="Resolved station name")
    anomaly_type: str = Field(..., description="Type of anomaly")
    severity: str = Field(..., description="Severity: low, medium, high, critical")
    lifecycle_status: str = Field(..., description="Lifecycle status")
    detected_at: datetime = Field(..., description="Detection timestamp")
    observed_value: Optional[float] = Field(..., description="Observed value")
    expected_value: Optional[float] = Field(..., description="Expected value")

    class Config:
        json_schema_extra = {
            "example": {
                "anomaly_id": 1,
                "station_id": "72",
                "anomaly_type": "unusual_pickups",
                "severity": "high",
                "lifecycle_status": "active",
                "detected_at": "2026-12-08T14:30:00",
                "observed_value": 2.0,
                "expected_value": 10.0,
            }
        }


class AnomalyDetail(AnomalyList):
    """Detailed anomaly information."""

    anomaly_score: Optional[float] = Field(..., description="Anomaly score (0.0-1.0)")
    description: Optional[str] = Field(..., description="Description")
    evidence: Optional[Dict[str, Any]] = Field(..., description="Evidence JSON")
    resolved_at: Optional[datetime] = Field(..., description="Resolution timestamp")
    created_at: datetime = Field(..., description="Created timestamp")


class AnomalyStatusUpdate(BaseModel):
    """Update anomaly lifecycle status."""

    lifecycle_status: str = Field(
        ..., description="New status: new, active, escalated, resolved, expired"
    )
    resolution_notes: Optional[str] = Field(None, description="Notes about resolution")

    class Config:
        json_schema_extra = {
            "example": {
                "lifecycle_status": "resolved",
                "resolution_notes": "Investigated and confirmed normal behavior",
            }
        }


# ============================================================================
# Routes
# ============================================================================


@router.get("/", response_model=List[AnomalyList], status_code=200)
def list_anomalies(
    limit: int = Query(50, ge=1, le=1000, description="Max results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    severity: Optional[str] = Query(None, description="Filter by severity"),
    status_filter: Optional[str] = Query(None, description="Filter by lifecycle status"),
    station_id: Optional[str] = Query(None, description="Filter by station"),
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    List anomalies with filtering.

    **Authorization:** Admin, Manager

    **Query Parameters:**
    - `limit`: Max results (1-1000)
    - `offset`: Pagination offset
    - `severity`: Filter by severity (low, medium, high, critical)
    - `status_filter`: Filter by lifecycle status (new, active, escalated, resolved, expired)
    - `station_id`: Filter by specific station
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Build dynamic query
        where_clauses = []
        params = []

        if severity:
            where_clauses.append("a.severity = %s")
            params.append(severity)

        if status_filter:
            where_clauses.append("a.lifecycle_status = %s")
            params.append(status_filter)

        if station_id:
            where_clauses.append("a.station_id = %s")
            params.append(station_id)

        where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

        cursor.execute(
            f"""
            SELECT a.anomaly_id, a.station_id, s.station_name, a.anomaly_type,
                   a.severity, a.lifecycle_status, a.detected_at,
                   a.observed_value, a.expected_value
            FROM station_anomalies a
            LEFT JOIN stations s ON s.station_id = a.station_id
            WHERE {where_sql}
            ORDER BY a.detected_at DESC
            LIMIT %s OFFSET %s
            """,
            params + [limit, offset],
        )

        anomalies = cursor.fetchall()
        cursor.close()
        conn.close()

        return [
            AnomalyList(
                anomaly_id=a[0],
                station_id=a[1],
                station_name=a[2],
                anomaly_type=a[3],
                severity=a[4],
                lifecycle_status=a[5],
                detected_at=a[6],
                observed_value=a[7],
                expected_value=a[8],
            )
            for a in anomalies
        ]

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error listing anomalies: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list anomalies")


@router.get("/{anomaly_id}", response_model=AnomalyDetail, status_code=200)
def get_anomaly(
    anomaly_id: int,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Get detailed anomaly information.

    **Authorization:** Admin, Manager
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT a.anomaly_id, a.station_id, s.station_name, a.anomaly_type,
                   a.severity, a.lifecycle_status, a.detected_at,
                   a.observed_value, a.expected_value, a.anomaly_score,
                   a.description, a.evidence, a.resolved_at, a.created_at
            FROM station_anomalies a
            LEFT JOIN stations s ON s.station_id = a.station_id
            WHERE a.anomaly_id = %s
            """,
            (anomaly_id,),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Anomaly {anomaly_id} not found"
            )

        return AnomalyDetail(
            anomaly_id=result[0],
            station_id=result[1],
            station_name=result[2],
            anomaly_type=result[3],
            severity=result[4],
            lifecycle_status=result[5],
            detected_at=result[6],
            observed_value=result[7],
            expected_value=result[8],
            anomaly_score=result[9],
            description=result[10],
            evidence=result[11],
            resolved_at=result[12],
            created_at=result[13],
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting anomaly: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get anomaly")


@router.patch("/{anomaly_id}/status", status_code=200)
def update_anomaly_status(
    anomaly_id: int,
    update: AnomalyStatusUpdate,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Update anomaly lifecycle status.

    **Authorization:** Admin, Manager

    **Valid transitions:**
    - new → active, resolved, expired
    - active → escalated, resolved, expired
    - escalated → resolved, expired
    - resolved → (no changes)
    - expired → (no changes)
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get current status
        cursor.execute("SELECT lifecycle_status FROM station_anomalies WHERE anomaly_id = %s", (anomaly_id,))
        result = cursor.fetchone()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail=f"Anomaly {anomaly_id} not found"
            )

        current_status = result[0]

        # Validate transition
        valid_transitions = {
            "new": ["active", "resolved", "expired"],
            "active": ["escalated", "resolved", "expired"],
            "escalated": ["resolved", "expired"],
            "resolved": [],
            "expired": [],
        }

        if update.lifecycle_status not in valid_transitions.get(current_status, []):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Cannot transition from {current_status} to {update.lifecycle_status}",
            )

        # Update status
        resolved_at = datetime.utcnow() if update.lifecycle_status == "resolved" else None

        cursor.execute(
            """
            UPDATE station_anomalies
            SET lifecycle_status = %s, resolved_at = %s, resolved_by = %s
            WHERE anomaly_id = %s
            """,
            (update.lifecycle_status, resolved_at, user["user_id"], anomaly_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(
            f"✓ Anomaly {anomaly_id} status updated: {current_status} → {update.lifecycle_status} by user {user['user_id']}"
        )

        return {
            "message": f"Anomaly status updated to {update.lifecycle_status}",
            "anomaly_id": anomaly_id,
        }

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error updating anomaly: {e}")
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to update anomaly")
