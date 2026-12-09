"""
BikeFlow FastAPI Backend (Phase 11)

REST API server for BikeFlow with:
- Role-based authentication (JWT tokens)
- Station queries and real-time data
- Anomaly detection monitoring
- Recommendation management
- Truck route optimization and tracking
- Driver route execution
- System health checks

Endpoints organized by router:
  /api/v1/auth/        - Authentication (login, logout, current user)
  /api/v1/health/      - Health checks
  /api/v1/stations/    - Station information and nearby search
  /api/v1/anomalies/   - Anomaly detection and monitoring
  /api/v1/recommendations/ - Recommendation management
  /api/v1/routes/      - Route creation and management
  /api/v1/driver/      - Driver route execution

Documentation: http://localhost:8080/docs
"""

from fastapi import FastAPI, HTTPException, status
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from contextlib import asynccontextmanager
import os
from pathlib import Path
from dotenv import load_dotenv

from utils import get_logger

# Load environment
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env", override=True)

logger = get_logger(__name__)

# ============================================================================
# Lifespan Events
# ============================================================================


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Handle startup and shutdown events."""
    # Startup
    logger.info("🚀 BikeFlow API starting up...")
    logger.info(f"   Environment: {os.getenv('APP_ENV', 'development')}")
    logger.info(f"   Debug: {os.getenv('DEBUG', 'false')}")
    yield
    # Shutdown
    logger.info("🛑 BikeFlow API shutting down...")


# ============================================================================
# Create FastAPI App
# ============================================================================

app = FastAPI(
    title="BikeFlow API",
    description="Bike-sharing optimization system with real-time monitoring",
    version="1.0.0",
    lifespan=lifespan,
)

# ============================================================================
# CORS Configuration
# ============================================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:8501,http://localhost:8080").split(","),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# Health Check Endpoint
# ============================================================================


@app.get("/health", tags=["health"])
def health_check():
    """
    Basic health check endpoint.

    Returns:
        {
            "status": "ok",
            "version": "1.0.0"
        }
    """
    return {"status": "ok", "version": "1.0.0"}


@app.get("/api/v1/health", tags=["health"])
def api_health_check():
    """API health check with version."""
    return {
        "status": "ok",
        "version": "1.0.0",
        "environment": os.getenv("APP_ENV", "development"),
    }


# ============================================================================
# Root Endpoint
# ============================================================================


@app.get("/", tags=["root"])
def root():
    """
    API root endpoint.

    Returns welcome message and links to documentation.
    """
    return {
        "message": "BikeFlow API v1.0.0",
        "docs": "/docs",
        "health": "/health",
        "openapi_schema": "/openapi.json",
    }


# ============================================================================
# Include Routers
# ============================================================================

from api.routers.auth import router as auth_router
from api.routers.agent_executions import router as agent_executions_router
from api.routers.health import router as health_router
from api.routers.overview import router as overview_router
from api.routers.station_catalog import router as station_catalog_router
from api.routers.stations import router as stations_router
from api.routers.anomalies import router as anomalies_router
from api.routers.recommendations import router as recommendations_router
from api.routers.routes import router as routes_router
from api.routers.driver import router as driver_router

app.include_router(auth_router)
logger.info("✓ Authentication router included")

app.include_router(agent_executions_router)
logger.info("✓ Agent execution router included")

app.include_router(health_router)
logger.info("✓ Health router included")

app.include_router(overview_router)
logger.info("✓ Dashboard overview router included")

app.include_router(station_catalog_router)
logger.info("✓ Public station catalog router included")

app.include_router(stations_router)
logger.info("✓ Stations router included")

app.include_router(anomalies_router)
logger.info("✓ Anomalies router included")

app.include_router(recommendations_router)
logger.info("✓ Recommendations router included")

app.include_router(routes_router)
logger.info("✓ Routes router included")

app.include_router(driver_router)
logger.info("✓ Driver router included")

# ============================================================================
# Error Handlers
# ============================================================================


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    """Handle HTTP exceptions with consistent format."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": exc.detail,
            "status_code": exc.status_code,
        },
    )


@app.exception_handler(Exception)
async def general_exception_handler(request, exc):
    """Handle unexpected exceptions."""
    logger.error(f"Unhandled exception: {type(exc).__name__}: {exc}")
    return {
        "error": "Internal server error",
        "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
    }


# ============================================================================
# Entry Point
# ============================================================================

if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("API_PORT", "8080"))
    reload = os.getenv("APP_ENV", "development") == "development"

    logger.info(f"Starting server on port {port} (reload={reload})")
    uvicorn.run(
        "api.main:app",
        host="0.0.0.0",
        port=port,
        reload=reload,
        log_level="info",
    )
