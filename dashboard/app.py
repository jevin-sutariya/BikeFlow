"""BikeFlow Streamlit Dashboard - Main Entry Point.

Role-based interface for bike-sharing operations:
- Public: Find nearby stations
- Manager/Admin: Operations dashboard
- Driver: Route execution
"""

import streamlit as st
from dashboard.auth import initialize_session, is_authenticated, get_current_user as get_auth_user, login, logout, get_user_role

# ============================================================================
# Page Configuration
# ============================================================================

st.set_page_config(
    page_title="BikeFlow - Bike Sharing Optimization",
    page_icon="🚴",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ============================================================================
# Session Initialization
# ============================================================================

initialize_session()

# ============================================================================
# Styling
# ============================================================================

st.markdown(
    """
    <style>
    .main {
        padding: 20px;
    }
    .stMetric {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)

# ============================================================================
# Authentication & Navigation
# ============================================================================

if not is_authenticated():
    # Login Page
    st.title("🚴 BikeFlow")
    st.subheader("Bike-Sharing Optimization System")

    with st.container():
        col1, col2, col3 = st.columns([1, 2, 1])

        with col2:
            st.write("---")
            st.markdown("### Log In")

            with st.form("login_form"):
                username = st.text_input("Username", placeholder="admin")
                password = st.text_input("Password", type="password", placeholder="password")
                submit = st.form_submit_button("Log In", use_container_width=True)

                if submit:
                    if username and password:
                        if login(username, password):
                            st.success("✅ Login successful!")
                            st.rerun()
                        else:
                            st.error("❌ Invalid credentials")
                    else:
                        st.error("Please enter username and password")

            st.write("---")
            st.markdown(
                """
                **Demo Accounts:**
                - Admin: `admin` / `admin123`
                - Manager: `manager` / `manager123`
                - Driver 1: `driver1` / `driver123`
                - Driver 2: `driver2` / `driver123`
                """
            )

else:
    # Main Application
    user = get_auth_user()
    user_role = get_user_role()

    # Sidebar with logout
    with st.sidebar:
        st.markdown(f"### Welcome, {user['full_name']}")
        st.markdown(f"**Role:** {user['role'].upper()}")

        if st.button("🚪 Logout", use_container_width=True):
            logout()
            st.rerun()

        st.markdown("---")

    # Route based on role
    if user_role == "admin" or user_role == "manager":
        # Admin/Manager Dashboard
        from dashboard.pages import manager

        manager.render()

    elif user_role == "driver":
        # Driver Dashboard
        from dashboard.pages import driver

        driver.render()

    else:
        # Public Dashboard
        from dashboard.pages import public_home

        public_home.render()

# ============================================================================
# Footer
# ============================================================================

st.markdown("---")
st.markdown(
    """
    <div style='text-align: center; color: #888; font-size: 12px;'>
    BikeFlow v1.0 | Distributed Systems Design | 2026
    </div>
    """,
    unsafe_allow_html=True,
)
