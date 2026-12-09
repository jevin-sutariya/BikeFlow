"""BikeFlow Streamlit API Client.

Wrapper for FastAPI backend communication with error handling and caching.
"""

import os

import requests
import streamlit as st
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import json

# Configuration
API_BASE_URL = os.getenv(
    "API_BASE_URL",
    "http://api:8080"
)
API_TIMEOUT = 10


class APIClient:
    """HTTP client for BikeFlow API."""

    def __init__(self, base_url: str = API_BASE_URL, timeout: int = API_TIMEOUT):
        self.base_url = base_url
        self.timeout = timeout

    def _get_headers(self) -> Dict[str, str]:
        """Get request headers with auth token."""
        headers = {"Content-Type": "application/json"}

        if "auth_token" in st.session_state:
            headers["Authorization"] = f"Bearer {st.session_state.auth_token}"

        return headers

    def _handle_response(self, response: requests.Response) -> Dict[str, Any]:
        """Handle API response and errors."""
        try:
            if response.status_code == 401:
                st.error("Session expired. Please log in again.")
                if "auth_token" in st.session_state:
                    del st.session_state.auth_token
                st.session_state.user = None
                st.rerun()

            if response.status_code == 403:
                st.error("Access denied. Insufficient permissions.")
                return None

            response.raise_for_status()
            return response.json()

        except requests.exceptions.HTTPError as e:
            st.error(f"API Error: {e.response.status_code} - {e.response.text}")
            return None
        except Exception as e:
            st.error(f"Error: {str(e)}")
            return None

    # ========================================================================
    # Authentication
    # ========================================================================

    def login(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        """Login and get auth token."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/auth/login",
                json={"username": username, "password": password},
                timeout=self.timeout,
            )

            if response.status_code == 401:
                return None
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Login failed: {str(e)}")
            return None

    def logout(self) -> bool:
        """Notify the API before the client clears the local session."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/auth/logout",
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response) is not None
        except Exception as e:
            st.error(f"Logout request failed: {str(e)}")
            return False

    def get_current_user(self) -> Optional[Dict[str, Any]]:
        """Get current user info."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/auth/me",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get user info: {str(e)}")
            return None

    # ========================================================================
    # Stations
    # ========================================================================

    def get_station_catalog_page(
        self,
        limit: int = 250,
        offset: int = 0,
        search: Optional[str] = None,
        status_filter: str = "all",
    ) -> Optional[Dict[str, Any]]:
        """Get a public, batched page of GBFS station data."""
        try:
            params = {
                "limit": limit,
                "offset": offset,
                "status_filter": status_filter,
            }
            if search:
                params["search"] = search
            response = requests.get(
                f"{self.base_url}/api/v1/stations/map",
                params=params,
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get station catalog: {str(e)}")
            return None

    def get_stations(self, limit: int = 100) -> Optional[List[Dict[str, Any]]]:
        """Get all stations."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/stations?limit={limit}",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get stations: {str(e)}")
            return None

    def get_station_detail(self, station_id: str) -> Optional[Dict[str, Any]]:
        """Get station details."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/stations/{station_id}",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get station: {str(e)}")
            return None

    def get_nearby_stations(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 2.0,
        limit: int = 20,
        bikes_available: bool = False,
        docks_available: bool = False,
    ) -> Optional[List[Dict[str, Any]]]:
        """Get nearby stations (public, no auth)."""
        try:
            params = {
                "latitude": latitude,
                "longitude": longitude,
                "radius_km": radius_km,
                "limit": limit,
                "bikes_available": bikes_available,
                "docks_available": docks_available,
            }

            response = requests.get(
                f"{self.base_url}/api/v1/stations/nearby",
                params=params,
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get nearby stations: {str(e)}")
            return None

    def get_station_status(self, station_id: str) -> Optional[Dict[str, Any]]:
        """Get live station status."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/stations/{station_id}/status",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            if response.status_code == 404:
                error = response.json().get("error")
                if error == f"No status data for station {station_id}":
                    return None

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get station status: {str(e)}")
            return None

    # ========================================================================
    # Anomalies
    # ========================================================================

    def get_anomalies(
        self,
        severity: Optional[str] = None,
        status_filter: Optional[str] = None,
        station_id: Optional[str] = None,
        limit: int = 50,
    ) -> Optional[List[Dict[str, Any]]]:
        """Get anomalies with filtering."""
        try:
            params = {
                "limit": limit,
            }
            if severity:
                params["severity"] = severity
            if status_filter:
                params["status_filter"] = status_filter
            if station_id:
                params["station_id"] = station_id

            response = requests.get(
                f"{self.base_url}/api/v1/anomalies",
                params=params,
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get anomalies: {str(e)}")
            return None

    def update_anomaly_status(
        self, anomaly_id: int, lifecycle_status: str, notes: Optional[str] = None
    ) -> bool:
        """Update anomaly lifecycle status."""
        try:
            response = requests.patch(
                f"{self.base_url}/api/v1/anomalies/{anomaly_id}/status",
                json={"lifecycle_status": lifecycle_status, "resolution_notes": notes},
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to update anomaly: {str(e)}")
            return False

    # ========================================================================
    # Recommendations
    # ========================================================================

    def get_recommendations(
        self,
        status_filter: Optional[str] = None,
        priority: Optional[str] = None,
        limit: int = 50,
    ) -> Optional[List[Dict[str, Any]]]:
        """Get recommendations with filtering."""
        try:
            params = {"limit": limit}
            if status_filter:
                params["status_filter"] = status_filter
            if priority:
                params["priority"] = priority

            response = requests.get(
                f"{self.base_url}/api/v1/recommendations",
                params=params,
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get recommendations: {str(e)}")
            return None

    def approve_recommendation(self, recommendation_id: int, notes: Optional[str] = None) -> bool:
        """Approve a recommendation."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/recommendations/{recommendation_id}/approve",
                json={"approval_notes": notes},
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to approve recommendation: {str(e)}")
            return False

    def reject_recommendation(self, recommendation_id: int, reason: str) -> bool:
        """Reject a recommendation."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/recommendations/{recommendation_id}/reject",
                json={"rejection_reason": reason},
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to reject recommendation: {str(e)}")
            return False

    # ========================================================================
    # Routes
    # ========================================================================

    def get_routes(
        self, status_filter: Optional[str] = None, truck_id: Optional[str] = None, limit: int = 50
    ) -> Optional[List[Dict[str, Any]]]:
        """Get routes with filtering."""
        try:
            params = {"limit": limit}
            if status_filter:
                params["status_filter"] = status_filter
            if truck_id:
                params["truck_id"] = truck_id

            response = requests.get(
                f"{self.base_url}/api/v1/routes",
                params=params,
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get routes: {str(e)}")
            return None

    def get_route_detail(self, route_id: int) -> Optional[Dict[str, Any]]:
        """Get route details with stops."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/routes/{route_id}",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get route: {str(e)}")
            return None

    def get_route_resources(self) -> Optional[Dict[str, Any]]:
        """Get active trucks and accepted recommendations eligible for routing."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/routes/resources",
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get route resources: {str(e)}")
            return None

    def create_route(
        self,
        recommendation_ids: List[int],
        truck_id: str,
        starting_station_id: str,
    ) -> Optional[Dict[str, Any]]:
        """Create route from recommendations."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/routes",
                json={
                    "recommendation_ids": recommendation_ids,
                    "truck_id": truck_id,
                    "starting_station_id": starting_station_id,
                },
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to create route: {str(e)}")
            return None

    def assign_route(self, route_id: int, driver_id: int) -> bool:
        """Assign driver to route."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/routes/{route_id}/assign",
                json={"driver_id": driver_id},
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to assign route: {str(e)}")
            return False

    def start_route(self, route_id: int) -> bool:
        """Start route execution."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/routes/{route_id}/start",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to start route: {str(e)}")
            return False

    # ========================================================================
    # Driver Routes
    # ========================================================================

    def get_my_routes(self) -> Optional[List[Dict[str, Any]]]:
        """Get driver's assigned routes."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/driver/routes",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get routes: {str(e)}")
            return None

    def get_my_route_detail(self, route_id: int) -> Optional[Dict[str, Any]]:
        """Get driver's specific route."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/driver/routes/{route_id}",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get route: {str(e)}")
            return None

    def arrive_at_stop(self, route_id: int, stop_id: int) -> bool:
        """Mark arrival at stop."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/driver/routes/{route_id}/stops/{stop_id}/arrive",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to mark arrival: {str(e)}")
            return False

    def complete_stop(self, route_id: int, stop_id: int, actual_bikes: int, notes: Optional[str] = None) -> bool:
        """Complete a stop."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/driver/routes/{route_id}/stops/{stop_id}/complete",
                json={"actual_bikes": actual_bikes, "notes": notes},
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to complete stop: {str(e)}")
            return False

    def complete_route(self, route_id: int) -> bool:
        """Complete entire route."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/driver/routes/{route_id}/complete",
                headers=self._get_headers(),
                timeout=self.timeout,
            )

            result = self._handle_response(response)
            return result is not None
        except Exception as e:
            st.error(f"Failed to complete route: {str(e)}")
            return False

    # ========================================================================
    # Health
    # ========================================================================

    def get_health(self) -> Optional[Dict[str, Any]]:
        """Get API health status."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/health",
                timeout=self.timeout,
            )

            return self._handle_response(response)
        except Exception as e:
            return None

    def get_services_health(self) -> Optional[Dict[str, Any]]:
        """Get detailed service health."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/health/services",
                headers=self._get_headers(),
                timeout=max(self.timeout, 75),
            )

            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to fetch service health: {str(e)}")
            return None

    def get_dashboard_overview(self) -> Optional[Dict[str, Any]]:
        """Get operational overview metrics and name-resolved records."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/overview",
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to fetch dashboard overview: {str(e)}")
            return None

    def start_agent_execution(self, execution_type: str) -> Optional[Dict[str, Any]]:
        """Submit an asynchronous agent execution request."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/agent-executions",
                json={"execution_type": execution_type},
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to start agent execution: {str(e)}")
            return None

    def get_agent_executions(
        self, limit: int = 20, offset: int = 0
    ) -> Optional[List[Dict[str, Any]]]:
        """Get recent agent execution history."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/agent-executions",
                params={"limit": limit, "offset": offset},
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get agent execution history: {str(e)}")
            return None

    def get_agent_execution(self, execution_id: str) -> Optional[Dict[str, Any]]:
        """Get current status and results for one execution."""
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/agent-executions/{execution_id}",
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to get agent execution: {str(e)}")
            return None

    def retry_agent_execution(self, execution_id: str) -> Optional[Dict[str, Any]]:
        """Retry a failed execution by submitting a new tracked run."""
        try:
            response = requests.post(
                f"{self.base_url}/api/v1/agent-executions/{execution_id}/retry",
                headers=self._get_headers(),
                timeout=self.timeout,
            )
            return self._handle_response(response)
        except Exception as e:
            st.error(f"Failed to retry agent execution: {str(e)}")
            return None


# Singleton instance
_client = None


def get_api_client() -> APIClient:
    """Get or create API client singleton."""
    global _client
    if _client is None:
        _client = APIClient()
    return _client
