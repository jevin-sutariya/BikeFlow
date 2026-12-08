"""JWT token utilities for BikeFlow authentication.

Handles:
- Token generation (login)
- Token validation (API requests)
- Token refresh (optional)
- User payload extraction
"""

import os
import jwt
from datetime import datetime, timedelta, timezone
from typing import Dict, Any, Optional
from dotenv import load_dotenv

# Load environment
load_dotenv()

# JWT Configuration
JWT_SECRET = os.getenv("JWT_SECRET", "bikeflow-secret-key-change-in-production")
JWT_ALGORITHM = "HS256"
JWT_EXPIRATION_HOURS = int(os.getenv("JWT_EXPIRATION_HOURS", "24"))


class TokenError(Exception):
    """Raised when token operations fail."""
    pass


def create_token(user_id: int, username: str, role: str, expires_in_hours: Optional[int] = None) -> str:
    """
    Create a JWT token for a user.

    Args:
        user_id: User ID from database
        username: Username
        role: User role (admin, manager, driver, public)
        expires_in_hours: Hours until token expires (uses default if None)

    Returns:
        JWT token string

    Raises:
        TokenError: If token creation fails
    """
    if expires_in_hours is None:
        expires_in_hours = JWT_EXPIRATION_HOURS

    try:
        payload = {
            "user_id": user_id,
            "username": username,
            "role": role,
            "exp": datetime.now(timezone.utc) + timedelta(hours=expires_in_hours),
            "iat": datetime.now(timezone.utc),
        }

        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)
        return token
    except Exception as e:
        raise TokenError(f"Failed to create token: {str(e)}")


def verify_token(token: str) -> Dict[str, Any]:
    """
    Verify and decode a JWT token.

    Args:
        token: JWT token string

    Returns:
        Decoded payload dictionary

    Raises:
        TokenError: If token is invalid or expired
    """
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        return payload
    except jwt.ExpiredSignatureError:
        raise TokenError("Token has expired")
    except jwt.InvalidTokenError as e:
        raise TokenError(f"Invalid token: {str(e)}")


def extract_user_from_token(token: str) -> Dict[str, Any]:
    """
    Extract user information from a valid token.

    Args:
        token: JWT token string

    Returns:
        Dictionary with user_id, username, and role

    Raises:
        TokenError: If token is invalid
    """
    payload = verify_token(token)
    return {
        "user_id": payload.get("user_id"),
        "username": payload.get("username"),
        "role": payload.get("role"),
    }


def is_token_expired(token: str) -> bool:
    """
    Check if a token is expired without raising an exception.

    Args:
        token: JWT token string

    Returns:
        True if expired, False otherwise
    """
    try:
        verify_token(token)
        return False
    except TokenError:
        return True
