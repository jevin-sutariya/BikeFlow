"""FastAPI dependencies for BikeFlow.

Provides:
- Database connection injection
- Authentication token verification
- Authorization checks by role
- Current user extraction
"""

from typing import Optional
from functools import lru_cache

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthCredentials

from database.connection import get_db_connection, DatabaseConnectionError
from utils.jwt_utils import extract_user_from_token, TokenError
from utils import get_logger

logger = get_logger(__name__)

# HTTP Bearer scheme for FastAPI
security = HTTPBearer()


def get_db():
    """
    Dependency to get database connection.

    Usage in route:
        @app.get("/data")
        def get_data(conn = Depends(get_db)):
            cursor = conn.cursor()
            ...
    """
    try:
        conn = get_db_connection(read_only=True)
        yield conn
    except DatabaseConnectionError as e:
        logger.error(f"Database connection failed: {e}")
        raise HTTPException(status_code=503, detail="Database unavailable")
    finally:
        if conn:
            conn.close()


async def get_current_user(credentials: HTTPAuthCredentials = Depends(security)):
    """
    Verify JWT token and extract current user.

    Raises:
        HTTPException: If token is missing, invalid, or expired

    Returns:
        Dictionary with user_id, username, role

    Usage in route:
        @app.get("/protected")
        def protected_route(user = Depends(get_current_user)):
            print(f"User {user['user_id']} accessing protected route")
    """
    if not credentials or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        user = extract_user_from_token(credentials.credentials)
        return user
    except TokenError as e:
        logger.warning(f"Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid token: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )


def require_role(*allowed_roles: str):
    """
    Dependency factory to check user role.

    Args:
        allowed_roles: One or more role names (e.g., "admin", "manager")

    Raises:
        HTTPException: If user role is not in allowed roles

    Usage in route:
        @app.delete("/admin/reset")
        def admin_only(user = Depends(require_role("admin"))):
            # Only admin can call this
            ...

        @app.patch("/route/{route_id}")
        def update_route(user = Depends(require_role("admin", "manager"))):
            # Admin or manager can call this
            ...
    """

    async def check_role(user = Depends(get_current_user)):
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Required roles: {', '.join(allowed_roles)}",
            )
        return user

    return check_role


@lru_cache(maxsize=1)
def get_config():
    """
    Load BikeFlow configuration (cached).

    Usage in route:
        @app.get("/config")
        def get_app_config(config = Depends(get_config)):
            return config.to_dict()
    """
    from config import get_config as load_config

    return load_config()
