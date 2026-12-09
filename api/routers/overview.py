"""Role-protected operational dashboard summary."""

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import require_role
from api.routers.station_catalog import get_live_station_counts
from database.connection import DatabaseConnectionError, get_db_connection
from utils import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/api/v1/overview", tags=["overview"])


@router.get("/")
def get_overview(user: dict = Depends(require_role("admin", "manager"))):
    """Return historical, live, and workflow metrics from their actual sources."""
    conn = None
    try:
        live_counts = get_live_station_counts()
        conn = get_db_connection(read_only=True)
        with conn.cursor() as cursor:
            cursor.execute("SELECT COUNT(*) FROM station_hourly_metrics")
            historical_metrics = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT
                    COUNT(*) FILTER (
                        WHERE detected_at >= CURRENT_TIMESTAMP - INTERVAL '24 hours'
                    ),
                    COUNT(*) FILTER (
                        WHERE severity = 'critical'
                          AND detected_at >= CURRENT_TIMESTAMP - INTERVAL '24 hours'
                    )
                FROM station_anomalies
                """
            )
            recent_anomalies, critical_anomalies = cursor.fetchone()
            cursor.execute(
                "SELECT COUNT(*) FROM recommendations WHERE status = 'pending'"
            )
            pending_recommendations = cursor.fetchone()[0]
            cursor.execute(
                "SELECT COUNT(*) FROM agent_runs WHERE status = 'running'"
            )
            active_agent_runs = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT agent_run_id, agent_name, started_at, completed_at, result_summary
                FROM agent_runs
                WHERE status = 'completed'
                ORDER BY completed_at DESC NULLS LAST
                LIMIT 1
                """
            )
            latest_run = cursor.fetchone()
            cursor.execute(
                """
                SELECT MAX(bucket_start)
                FROM station_hourly_metrics
                """
            )
            latest_historical_update = cursor.fetchone()[0]
            cursor.execute("SELECT MAX(recorded_at) FROM realtime_metrics")
            latest_persisted_live_update = cursor.fetchone()[0]
            cursor.execute(
                """
                SELECT a.anomaly_id, a.station_id, s.station_name, a.severity,
                       a.anomaly_type, a.observed_value, a.expected_value,
                       a.detected_at
                FROM station_anomalies a
                LEFT JOIN stations s ON s.station_id = a.station_id
                ORDER BY a.detected_at DESC
                LIMIT 5
                """
            )
            anomalies = [
                {
                    "anomaly_id": row[0],
                    "station_id": row[1],
                    "station_name": row[2],
                    "severity": row[3],
                    "anomaly_type": row[4],
                    "observed_value": row[5],
                    "expected_value": row[6],
                    "detected_at": row[7],
                }
                for row in cursor.fetchall()
            ]
            cursor.execute(
                """
                SELECT r.recommendation_id, r.source_station_id,
                       source.station_name, r.target_station_id,
                       target.station_name, r.suggested_bike_count,
                       r.explanation, r.created_at, r.status, r.priority
                FROM recommendations r
                LEFT JOIN stations source ON source.station_id = r.source_station_id
                LEFT JOIN stations target ON target.station_id = r.target_station_id
                WHERE r.status = 'pending'
                ORDER BY r.priority_score DESC NULLS LAST, r.created_at DESC
                LIMIT 5
                """
            )
            approvals = [
                {
                    "recommendation_id": row[0],
                    "source_station_id": row[1],
                    "source_station_name": row[2],
                    "target_station_id": row[3],
                    "target_station_name": row[4],
                    "suggested_bike_count": row[5],
                    "explanation": row[6],
                    "created_at": row[7],
                    "status": row[8],
                    "priority": row[9],
                }
                for row in cursor.fetchall()
            ]
            cursor.execute(
                "SELECT COUNT(*) FROM truck_routes WHERE status = 'active'"
            )
            active_routes = cursor.fetchone()[0]

        return {
            "metrics": {
                "total_stations": live_counts["total"],
                "stations_with_live_data": live_counts["live"],
                "stations_without_live_data": live_counts["without_live"],
                "total_historical_metrics": historical_metrics,
                "recent_anomalies": recent_anomalies,
                "critical_anomalies": critical_anomalies,
                "pending_recommendations": pending_recommendations,
                "active_agent_runs": active_agent_runs,
                "active_routes": active_routes,
            },
            "latest_successful_agent_run": (
                {
                    "agent_run_id": str(latest_run[0]),
                    "agent_name": latest_run[1],
                    "started_at": latest_run[2],
                    "completed_at": latest_run[3],
                    "result_summary": latest_run[4],
                }
                if latest_run
                else None
            ),
            "latest_data_update": {
                "historical_metrics": latest_historical_update,
                "persisted_realtime_snapshot": latest_persisted_live_update,
                "gbfs_feed": live_counts["last_updated"],
            },
            "recent_anomalies": anomalies,
            "pending_approvals": approvals,
        }
    except DatabaseConnectionError as exc:
        logger.error("Overview database query failed: %s", exc)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Overview data unavailable",
        )
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Could not build dashboard overview")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not load dashboard overview",
        )
    finally:
        if conn:
            conn.close()
