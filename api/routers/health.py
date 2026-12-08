"""Health check routes for BikeFlow services.

Endpoints:
  GET /api/v1/health        - API health
  GET /api/v1/health/services - Detailed service status
"""

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException, status
from datetime import datetime
from typing import Dict, Any

from database.connection import get_db_connection, DatabaseConnectionError
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/health", tags=["health"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class ServiceStatus(BaseModel):
    """Status of a single service."""

    name: str = Field(..., description="Service name")
    status: str = Field(..., description="Status: 'ok' or 'error'")
    details: str = Field(..., description="Additional details")
    checked_at: datetime = Field(..., description="When status was checked")


class HealthResponse(BaseModel):
    """Health check response."""

    status: str = Field(..., description="Overall status: 'healthy' or 'degraded'")
    version: str = Field(..., description="API version")
    timestamp: datetime = Field(..., description="Check timestamp")
    services: Dict[str, ServiceStatus] = Field(..., description="Service statuses")


# ============================================================================
# Routes
# ============================================================================


@router.get("/services", response_model=HealthResponse, status_code=200)
def get_services_health():
    """
    Get detailed health status of all services.

    Returns status of:
    - PostgreSQL database
    - Kafka broker (optional)
    - GBFS API (optional)
    """
    services = {}

    # ========================================================================
    # 1. Database Health
    # ========================================================================
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()
        cursor.execute("SELECT version()")
        version = cursor.fetchone()[0]
        cursor.close()
        conn.close()

        services["database"] = ServiceStatus(
            name="PostgreSQL",
            status="ok",
            details=f"Connected. {version.split(',')[0]}",
            checked_at=datetime.utcnow(),
        )
    except DatabaseConnectionError as e:
        services["database"] = ServiceStatus(
            name="PostgreSQL",
            status="error",
            details=f"Connection failed: {str(e)}",
            checked_at=datetime.utcnow(),
        )
    except Exception as e:
        services["database"] = ServiceStatus(
            name="PostgreSQL",
            status="error",
            details=f"Check failed: {str(e)}",
            checked_at=datetime.utcnow(),
        )

    # ========================================================================
    # 2. Kafka Health (optional)
    # ========================================================================
    try:
        # Optional: Try to get Kafka bootstrap servers from config
        from config import get_config

        config = get_config()
        kafka_servers = config.kafka.bootstrap_servers

        # For now, just report as unconfigured if no server info
        if not kafka_servers:
            services["kafka"] = ServiceStatus(
                name="Kafka",
                status="ok",
                details="Not configured",
                checked_at=datetime.utcnow(),
            )
        else:
            # In a real implementation, would attempt connection
            services["kafka"] = ServiceStatus(
                name="Kafka",
                status="ok",
                details=f"Configured: {kafka_servers}",
                checked_at=datetime.utcnow(),
            )
    except Exception as e:
        services["kafka"] = ServiceStatus(
            name="Kafka",
            status="error",
            details=f"Check failed: {str(e)}",
            checked_at=datetime.utcnow(),
        )

    # ========================================================================
    # 3. GBFS API Health (optional)
    # ========================================================================
    try:
        from agents.realtime.api_client import CitiBikeAPIClient

        # Try to fetch station info
        client = CitiBikeAPIClient()
        stations = client.get_all_stations()

        services["gbfs"] = ServiceStatus(
            name="Citi Bike GBFS",
            status="ok",
            details=f"Reachable. {len(stations)} stations available",
            checked_at=datetime.utcnow(),
        )
    except Exception as e:
        services["gbfs"] = ServiceStatus(
            name="Citi Bike GBFS",
            status="error",
            details=f"Check failed: {str(e)}",
            checked_at=datetime.utcnow(),
        )

    # ========================================================================
    # Determine Overall Status
    # ========================================================================
    errors = sum(1 for s in services.values() if s.status == "error")
    overall_status = "degraded" if errors > 0 else "healthy"

    if errors > 0 and "database" in services and services["database"].status == "error":
        overall_status = "unhealthy"

    logger.info(f"Health check: {overall_status} ({errors} services with issues)")

    return HealthResponse(
        status=overall_status,
        version="1.0.0",
        timestamp=datetime.utcnow(),
        services=services,
    )
