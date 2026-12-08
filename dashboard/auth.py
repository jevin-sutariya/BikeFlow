"""Streamlit authentication state management."""

import streamlit as st
from dashboard.api_client import get_api_client


def initialize_session():
    """Initialize session state variables."""
    if "auth_token" not in st.session_state:
        st.session_state.auth_token = None
    if "user" not in st.session_state:
        st.session_state.user = None


def is_authenticated() -> bool:
    """Check if user is authenticated."""
    return st.session_state.get("auth_token") is not None


def get_current_user() -> dict | None:
    """Get current authenticated user."""
    return st.session_state.get("user")


def get_user_role() -> str | None:
    """Get current user role."""
    user = get_current_user()
    return user.get("role") if user else None


def login(username: str, password: str) -> bool:
    """Login user and store credentials."""
    client = get_api_client()
    result = client.login(username, password)

    if result:
        st.session_state.auth_token = result["access_token"]
        st.session_state.user = {
            "user_id": result["user_id"],
            "username": result["username"],
            "role": result["role"],
            "full_name": result["full_name"],
        }
        return True

    return False


def logout():
    """Logout user and clear credentials."""
    st.session_state.auth_token = None
    st.session_state.user = None


def require_auth(func):
    """Decorator to require authentication for a page."""

    def wrapper(*args, **kwargs):
        if not is_authenticated():
            st.error("🔒 Please log in first")
            st.stop()
        return func(*args, **kwargs)

    return wrapper


def require_role(*allowed_roles: str):
    """Decorator to require specific role."""

    def decorator(func):
        def wrapper(*args, **kwargs):
            if not is_authenticated():
                st.error("🔒 Please log in first")
                st.stop()

            user_role = get_user_role()
            if user_role not in allowed_roles:
                st.error(f"❌ Access denied. Required roles: {', '.join(allowed_roles)}")
                st.stop()

            return func(*args, **kwargs)

        return wrapper

    return decorator
