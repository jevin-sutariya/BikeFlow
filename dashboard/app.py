"""BikeFlow Streamlit dashboard with one role-aware navigation."""

import streamlit as st
from dashboard.api_client import get_api_client
from dashboard.auth import (
    get_current_user,
    get_user_role,
    initialize_session,
    is_authenticated,
    login,
    logout,
)

st.set_page_config(
    page_title="BikeFlow - Bike Sharing Optimization",
    page_icon="🚴",
    layout="wide",
    initial_sidebar_state="expanded",
)

initialize_session()
st.markdown(
    """
    <style>
    .main { padding: 20px; }
    .stMetric { background-color: #f0f2f6; padding: 16px; border-radius: 10px; }
    </style>
    """,
    unsafe_allow_html=True,
)

PUBLIC_SECTIONS = ["Public Map", "Stations"]
MANAGER_SECTIONS = [
    "Overview",
    "Anomalies",
    "Recommendations",
    "Routes",
    "Agent Execution",
    "System Health",
]


def render_login() -> None:
    st.title("BikeFlow")
    st.subheader("Bike-sharing operations and station availability")
    left, center, right = st.columns([1, 1.5, 1])
    with center:
        st.markdown("### Sign in")
        show_password = st.checkbox("Show password", key="show_login_password")
        with st.form("bikeflow_login"):
            username = st.text_input("Username")
            password = st.text_input(
                "Password",
                type="default" if show_password else "password",
            )
            submitted = st.form_submit_button("Log in", use_container_width=True)
        if submitted:
            if not username or not password:
                st.error("Enter both username and password.")
            elif login(username, password):
                user = get_current_user() or {}
                role = user.get("role")
                st.session_state["main_navigation"] = (
                    "Routes" if role == "driver" else "Overview"
                )
                st.rerun()
            else:
                st.error("Invalid username or password.")
        st.caption("Public Map and Stations remain available without signing in.")


def render_logout() -> None:
    user = get_current_user() or {}
    st.title("Login / Logout")
    st.write(f"Signed in as **{user.get('full_name', user.get('username', 'user'))}**.")
    st.write(f"Role: **{(user.get('role') or 'unknown').title()}**")
    if st.button("Log out", type="primary"):
        get_api_client().logout()
        logout()
        st.session_state["main_navigation"] = "Public Map"
        st.rerun()


def main() -> None:
    user = get_current_user()
    role = get_user_role()
    sections = list(PUBLIC_SECTIONS)
    if role in {"admin", "manager"}:
        sections.extend(MANAGER_SECTIONS)
        if role == "admin":
            sections.append("Distributed System / Infrastructure")
    elif role == "driver":
        sections.append("Routes")
    sections.append("Login / Logout")

    with st.sidebar:
        st.title("BikeFlow")
        if user:
            st.caption(
                f"{user.get('full_name', user.get('username', 'User'))} "
                f"· {(role or 'unknown').title()}"
            )
        selected = st.radio(
            "Navigation",
            sections,
            key="main_navigation",
        )

    if selected == "Public Map":
        from dashboard.pages.stations import render_public_map

        render_public_map()
    elif selected == "Stations":
        from dashboard.pages.stations import render_stations

        render_stations()
    elif selected == "Login / Logout":
        if is_authenticated():
            render_logout()
        else:
            render_login()
    elif role == "admin" and selected == "Distributed System / Infrastructure":
        from dashboard.pages.infrastructure import render

        render()
    elif role in {"admin", "manager"} and selected in MANAGER_SECTIONS:
        from dashboard.pages import manager

        manager.render_section(selected)
    elif role == "driver" and selected == "Routes":
        from dashboard.pages import driver

        driver.render()
    else:
        st.error("This section is unavailable for your account.")
        st.info("Use Login / Logout to authenticate or choose a public section.")

    st.markdown("---")
    st.caption("BikeFlow · Historical analytics and live GBFS availability are kept distinct.")


main()

st.markdown("---")
st.markdown(
    """
    <div style='text-align: center; color: #888; font-size: 12px;'>
    BikeFlow v1.0 | Distributed Systems Design | 2026
    </div>
    """,
    unsafe_allow_html=True,
)
