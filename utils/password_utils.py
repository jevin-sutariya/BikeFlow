"""Password hashing utilities for BikeFlow authentication.

Uses bcrypt for secure password hashing with salt.
"""

import bcrypt
from typing import Union


class PasswordError(Exception):
    """Raised when password operations fail."""
    pass


def hash_password(password: str) -> str:
    """
    Hash a password using bcrypt.

    Args:
        password: Plain text password

    Returns:
        Hashed password string

    Raises:
        PasswordError: If hashing fails
    """
    if not password:
        raise PasswordError("Password cannot be empty")

    try:
        # bcrypt automatically handles salt generation
        # Cost factor (rounds) set to 12 for good security/performance balance
        hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12))
        return hashed.decode("utf-8")
    except Exception as e:
        raise PasswordError(f"Failed to hash password: {str(e)}")


def verify_password(password: str, hashed_password: str) -> bool:
    """
    Verify a password against its hash.

    Args:
        password: Plain text password to verify
        hashed_password: Hashed password from database

    Returns:
        True if password matches, False otherwise

    Raises:
        PasswordError: If verification fails
    """
    if not password or not hashed_password:
        raise PasswordError("Password and hash cannot be empty")

    try:
        return bcrypt.checkpw(password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception as e:
        raise PasswordError(f"Failed to verify password: {str(e)}")
