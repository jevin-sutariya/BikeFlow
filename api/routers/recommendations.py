"""Recommendations API routes for BikeFlow.

Endpoints:
  GET  /api/v1/recommendations             - List recommendations
  GET  /api/v1/recommendations/{id}        - Get details
  POST /api/v1/recommendations/{id}/approve - Approve recommendation
  POST /api/v1/recommendations/{id}/reject  - Reject recommendation
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status, Depends, Query
from datetime import datetime
from typing import List, Optional, Dict, Any

from database.connection import get_db_connection, DatabaseConnectionError
from api.dependencies import get_current_user, require_role
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/recommendations", tags=["recommendations"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class RecommendationList(BaseModel):
    """Recommendation in list view."""

    recommendation_id: int = Field(..., description="Recommendation ID")
    source_station_id: str = Field(..., description="Source station (source of bikes)")
    source_station_name: Optional[str] = Field(None, description="Resolved source station name")
    target_station_id: str = Field(..., description="Target station (receiver of bikes)")
    target_station_name: Optional[str] = Field(None, description="Resolved target station name")
    suggested_bike_count: int = Field(..., description="Bikes to transfer")
    explanation: Optional[str] = Field(None, description="Reason for recommendation")
    priority: str = Field(..., description="Priority: low, medium, high, critical")
    priority_score: float = Field(..., description="Priority score (0.0-1.0)")
    status: str = Field(..., description="Status: pending, accepted, rejected, completed")
    created_at: datetime = Field(..., description="Created timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "recommendation_id": 1,
                "source_station_id": "72",
                "target_station_id": "79",
                "suggested_bike_count": 15,
                "priority": "high",
                "priority_score": 0.78,
                "status": "pending",
                "created_at": "2026-12-08T14:30:00",
            }
        }


class RecommendationDetail(RecommendationList):
    """Detailed recommendation information."""

    explanation: Optional[str] = Field(..., description="Explanation")
    evidence: Optional[Dict[str, Any]] = Field(..., description="Evidence JSON")
    approved_by: Optional[int] = Field(..., description="User ID who approved")
    approved_at: Optional[datetime] = Field(..., description="Approval timestamp")
    rejected_by: Optional[int] = Field(..., description="User ID who rejected")
    rejected_at: Optional[datetime] = Field(..., description="Rejection timestamp")
    rejection_reason: Optional[str] = Field(..., description="Rejection reason")
    assigned_route_id: Optional[int] = Field(..., description="Assigned route ID")


class ApproveRecommendation(BaseModel):
    """Approve a recommendation."""

    approval_notes: Optional[str] = Field(None, description="Optional approval notes")

    class Config:
        json_schema_extra = {"example": {"approval_notes": "Approved by manager"}}


class RejectRecommendation(BaseModel):
    """Reject a recommendation."""

    rejection_reason: str = Field(..., description="Reason for rejection")

    class Config:
        json_schema_extra = {"example": {"rejection_reason": "Source station too far from depot"}}


# ============================================================================
# Routes
# ============================================================================


@router.get("/", response_model=List[RecommendationList], status_code=200)
def list_recommendations(
    limit: int = Query(50, ge=1, le=1000, description="Max results"),
    offset: int = Query(0, ge=0, description="Offset for pagination"),
    status_filter: Optional[str] = Query(None, description="Filter by status"),
    priority: Optional[str] = Query(None, description="Filter by priority"),
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    List recommendations with filtering.

    **Authorization:** Admin, Manager

    **Query Parameters:**
    - `limit`: Max results (1-1000)
    - `offset`: Pagination offset
    - `status_filter`: Filter by status (pending, accepted, rejected, completed)
    - `priority`: Filter by priority (low, medium, high, critical)
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Build dynamic query
        where_clauses = []
        params = []

        if status_filter:
            where_clauses.append("status = %s")
            params.append(status_filter)

        if priority:
            where_clauses.append("priority = %s")
            params.append(priority)

        where_sql = " AND ".join(where_clauses) if where_clauses else "1=1"

        cursor.execute(
            f"""
            SELECT r.recommendation_id, r.source_station_id, source.station_name,
                   r.target_station_id, target.station_name, r.suggested_bike_count,
                   r.explanation, r.priority, r.priority_score, r.status, r.created_at
            FROM recommendations r
            LEFT JOIN stations source ON source.station_id = r.source_station_id
            LEFT JOIN stations target ON target.station_id = r.target_station_id
            WHERE {where_sql}
            ORDER BY r.priority_score DESC, r.created_at DESC
            LIMIT %s OFFSET %s
            """,
            params + [limit, offset],
        )

        recommendations = cursor.fetchall()
        cursor.close()
        conn.close()

        return [
            RecommendationList(
                recommendation_id=r[0],
                source_station_id=r[1],
                source_station_name=r[2],
                target_station_id=r[3],
                target_station_name=r[4],
                suggested_bike_count=r[5],
                explanation=r[6],
                priority=r[7],
                priority_score=r[8],
                status=r[9],
                created_at=r[10],
            )
            for r in recommendations
        ]

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error listing recommendations: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to list recommendations"
        )


@router.get("/{recommendation_id}", response_model=RecommendationDetail, status_code=200)
def get_recommendation(
    recommendation_id: int,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Get detailed recommendation information.

    **Authorization:** Admin, Manager
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT r.recommendation_id, r.source_station_id, source.station_name,
                   r.target_station_id, target.station_name, r.suggested_bike_count,
                   r.explanation, r.priority, r.priority_score, r.status, r.created_at,
                   r.evidence, r.approved_by, r.approved_at,
                   r.rejected_by, r.rejected_at, r.rejection_reason,
                   r.assigned_route_id
            FROM recommendations r
            LEFT JOIN stations source ON source.station_id = r.source_station_id
            LEFT JOIN stations target ON target.station_id = r.target_station_id
            WHERE r.recommendation_id = %s
            """,
            (recommendation_id,),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recommendation {recommendation_id} not found",
            )

        return RecommendationDetail(
            recommendation_id=result[0],
            source_station_id=result[1],
            source_station_name=result[2],
            target_station_id=result[3],
            target_station_name=result[4],
            suggested_bike_count=result[5],
            explanation=result[6],
            priority=result[7],
            priority_score=result[8],
            status=result[9],
            created_at=result[10],
            evidence=result[11],
            approved_by=result[12],
            approved_at=result[13],
            rejected_by=result[14],
            rejected_at=result[15],
            rejection_reason=result[16],
            assigned_route_id=result[17],
        )

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error getting recommendation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to get recommendation"
        )


@router.post("/{recommendation_id}/approve", status_code=200)
def approve_recommendation(
    recommendation_id: int,
    request: ApproveRecommendation,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Approve a recommendation for execution.

    **Authorization:** Admin, Manager

    **Status transitions:**
    - pending → accepted
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get current status
        cursor.execute("SELECT status FROM recommendations WHERE recommendation_id = %s", (recommendation_id,))
        result = cursor.fetchone()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recommendation {recommendation_id} not found",
            )

        current_status = result[0]

        if current_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Can only approve pending recommendations. Current status: {current_status}",
            )

        # Update status
        cursor.execute(
            """
            UPDATE recommendations
            SET status = 'accepted', approved_by = %s, approved_at = %s
            WHERE recommendation_id = %s
            """,
            (user["user_id"], datetime.utcnow(), recommendation_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Recommendation {recommendation_id} approved by user {user['user_id']}")

        return {
            "message": "Recommendation approved",
            "recommendation_id": recommendation_id,
            "status": "accepted",
        }

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error approving recommendation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to approve recommendation"
        )


@router.post("/{recommendation_id}/reject", status_code=200)
def reject_recommendation(
    recommendation_id: int,
    request: RejectRecommendation,
    user: dict = Depends(require_role("admin", "manager")),
):
    """
    Reject a recommendation.

    **Authorization:** Admin, Manager

    **Status transitions:**
    - pending → rejected
    """
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        # Get current status
        cursor.execute("SELECT status FROM recommendations WHERE recommendation_id = %s", (recommendation_id,))
        result = cursor.fetchone()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Recommendation {recommendation_id} not found",
            )

        current_status = result[0]

        if current_status != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Can only reject pending recommendations. Current status: {current_status}",
            )

        # Update status
        cursor.execute(
            """
            UPDATE recommendations
            SET status = 'rejected', rejected_by = %s, rejected_at = %s, rejection_reason = %s
            WHERE recommendation_id = %s
            """,
            (user["user_id"], datetime.utcnow(), request.rejection_reason, recommendation_id),
        )

        conn.commit()
        cursor.close()
        conn.close()

        logger.info(f"✓ Recommendation {recommendation_id} rejected by user {user['user_id']}")

        return {
            "message": "Recommendation rejected",
            "recommendation_id": recommendation_id,
            "status": "rejected",
            "reason": request.rejection_reason,
        }

    except HTTPException:
        raise
    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Database unavailable")
    except Exception as e:
        logger.error(f"Error rejecting recommendation: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Failed to reject recommendation"
        )
