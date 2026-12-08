"""Authentication routes for BikeFlow.

Endpoints:
  POST /api/v1/auth/login    - Login with credentials
  POST /api/v1/auth/logout   - Logout (clears token on client)
  GET  /api/v1/auth/me       - Get current user info
"""

from pydantic import BaseModel, EmailStr, Field
from fastapi import APIRouter, HTTPException, status, Depends
from datetime import datetime

from database.connection import get_db_connection, DatabaseConnectionError
from api.dependencies import get_current_user 
from utils.jwt_utils import create_token, TokenError
from utils.password_utils import verify_password, PasswordError
from utils import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


# ============================================================================
# Pydantic Schemas
# ============================================================================

class LoginRequest(BaseModel):
    """Login request with username and password."""

    username: str = Field(..., min_length=3, max_length=50, description="Username")
    password: str = Field(..., min_length=6, description="Password")

    class Config:
        json_schema_extra = {
            "example": {
                "username": "admin",
                "password": "admin123",
            }
        }


class LoginResponse(BaseModel):
    """Successful login response with token."""

    access_token: str = Field(..., description="JWT token for API requests")
    token_type: str = Field(default="bearer", description="Token type")
    user_id: int = Field(..., description="User ID")
    username: str = Field(..., description="Username")
    role: str = Field(..., description="User role")
    full_name: str = Field(..., description="Full name")

    class Config:
        json_schema_extra = {
            "example": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "user_id": 1,
                "username": "admin",
                "role": "admin",
                "full_name": "Administrator",
            }
        }


class UserInfo(BaseModel):
    """Current user information."""

    user_id: int = Field(..., description="User ID")
    username: str = Field(..., description="Username")
    email: str = Field(..., description="Email address")
    full_name: str = Field(..., description="Full name")
    role: str = Field(..., description="User role")
    is_active: bool = Field(..., description="Is active")
    last_login_at: datetime | None = Field(..., description="Last login timestamp")

    class Config:
        json_schema_extra = {
            "example": {
                "user_id": 1,
                "username": "admin",
                "email": "admin@bikeflow.local",
                "full_name": "Administrator",
                "role": "admin",
                "is_active": True,
                "last_login_at": "2026-12-08T14:30:00",
            }
        }


class LogoutResponse(BaseModel):
    """Logout response."""

    message: str = Field(default="Logged out successfully")

    class Config:
        json_schema_extra = {"example": {"message": "Logged out successfully"}}


# ============================================================================
# Routes
# ============================================================================


@router.post("/login", response_model=LoginResponse, status_code=200)
def login(request: LoginRequest):
    """
    Login with username and password.

    Returns a JWT token to use for subsequent API calls.

    Example:
        POST /api/v1/auth/login
        {
            "username": "admin",
            "password": "admin123"
        }

        Response:
        {
            "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
            "token_type": "bearer",
            "user_id": 1,
            "username": "admin",
            "role": "admin",
            "full_name": "Administrator"
        }

    Then use the token in subsequent requests:
        Authorization: Bearer <token>
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        # Find user by username
        cursor.execute(
            """
            SELECT u.user_id, u.username, u.email, u.full_name, u.password_hash,
                   u.is_active, u.last_login_at, r.role_name
            FROM users u
            JOIN roles r ON u.role_id = r.role_id
            WHERE u.username = %s
            """,
            (request.username,),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            logger.warning(f"Login failed: User '{request.username}' not found")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid username or password",
            )

        (
            user_id,
            username,
            email,
            full_name,
            password_hash,
            is_active,
            last_login_at,
            role,
        ) = result

        if not is_active:
            logger.warning(f"Login failed: User '{username}' is inactive")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account is inactive",
            )

        # Verify password
        try:
            if not verify_password(request.password, password_hash):
                logger.warning(f"Login failed: Invalid password for user '{username}'")
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid username or password",
                )
        except PasswordError as e:
            logger.error(f"Password verification error: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Authentication system error",
            )

        # Generate token
        try:
            token = create_token(user_id=user_id, username=username, role=role)
        except TokenError as e:
            logger.error(f"Token generation failed: {e}")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to generate authentication token",
            )

        logger.info(f"✓ User '{username}' logged in successfully")

        return LoginResponse(
            access_token=token,
            token_type="bearer",
            user_id=user_id,
            username=username,
            role=role,
            full_name=full_name,
        )

    except DatabaseConnectionError as e:
        logger.error(f"Database error during login: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error during login: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Login failed",
        )


@router.post("/logout", response_model=LogoutResponse, status_code=200)
def logout(user: dict = Depends(get_current_user)):
    """
    Logout the current user.

    Note: Tokens are stateless and expire after 24 hours.
    This endpoint is primarily for UI/client cleanup.
    """
    logger.info(f"✓ User '{user['username']}' logged out")
    return LogoutResponse(message="Logged out successfully")


@router.get("/me", response_model=UserInfo, status_code=200)
def get_current_user_info(user: dict = Depends(get_current_user)):
    """
    Get current user information.

    Returns details about the authenticated user.
    """
    try:
        conn = get_db_connection(read_only=True)
        cursor = conn.cursor()

        cursor.execute(
            """
            SELECT user_id, username, email, full_name, is_active, last_login_at
            FROM users
            WHERE user_id = %s
            """,
            (user["user_id"],),
        )

        result = cursor.fetchone()
        cursor.close()
        conn.close()

        if not result:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found",
            )

        user_id, username, email, full_name, is_active, last_login_at = result

        return UserInfo(
            user_id=user_id,
            username=username,
            email=email,
            full_name=full_name,
            role=user["role"],
            is_active=is_active,
            last_login_at=last_login_at,
        )

    except DatabaseConnectionError as e:
        logger.error(f"Database error: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database unavailable",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error retrieving user info: {e}")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to retrieve user information",
        )
