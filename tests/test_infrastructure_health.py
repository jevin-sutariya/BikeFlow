import sys
from types import ModuleType, SimpleNamespace
from pathlib import Path

from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from agents.realtime.api_client import CitiBikeAPIClient
from api.dependencies import get_current_user
from api.main import app
from api.routers import health
from dashboard.api_client import APIClient


def test_service_health_sends_authentication(monkeypatch):
    sent = {}

    def fake_get(url, **kwargs):
        sent.update(kwargs)
        return SimpleNamespace(
            status_code=200,
            raise_for_status=lambda: None,
            json=lambda: {"services": {}},
        )

    client = APIClient()
    monkeypatch.setattr(client, "_get_headers", lambda: {"Authorization": "Bearer token"})
    monkeypatch.setattr("dashboard.api_client.requests.get", fake_get)

    assert client.get_services_health() == {"services": {}}
    assert sent["headers"]["Authorization"] == "Bearer token"


def test_empty_gbfs_feed_is_degraded(monkeypatch):
    class Cursor:
        def execute(self, _query):
            pass

        def fetchone(self):
            return ("PostgreSQL test",)

        def close(self):
            pass

    class Connection:
        def cursor(self):
            return Cursor()

        def close(self):
            pass

    monkeypatch.setattr(health, "get_db_connection", lambda **_kwargs: Connection())
    monkeypatch.setenv("KAFKA_BOOTSTRAP_SERVERS", "")
    monkeypatch.setattr(CitiBikeAPIClient, "get_all_stations", lambda _self: [])

    result = health.get_services_health(user={"role": "admin"})

    assert result.services["gbfs"].status == "error"
    assert result.status == "degraded"


def test_detailed_health_requires_authorized_role():
    client = TestClient(app)
    app.dependency_overrides[get_current_user] = lambda: {"role": "driver"}
    try:
        assert client.get("/api/v1/health/services").status_code == 403
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_infrastructure_navigation_is_admin_only(monkeypatch):
    stations_page = ModuleType("dashboard.pages.stations")
    stations_page.render_public_map = lambda: None
    monkeypatch.setitem(sys.modules, "dashboard.pages.stations", stations_page)
    monkeypatch.setattr(
        APIClient,
        "get_services_health",
        lambda _self: {
            "services": {
                "database": {
                    "name": "PostgreSQL",
                    "status": "ok",
                    "checked_at": "2026-01-01T00:00:00",
                }
            }
        },
    )
    section = "Distributed System / Infrastructure"
    for role in ("admin", "manager", "driver"):
        app_test = AppTest.from_file(
            Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
        )
        app_test.session_state["auth_token"] = "test-token"
        app_test.session_state["user"] = {"role": role}
        app_test.run()
        assert not app_test.exception
        assert (section in app_test.radio[0].options) == (role == "admin")
        if role == "admin":
            app_test.radio[0].set_value(section).run()
            assert not app_test.exception
            assert app_test.title[0].value == section
            assert all(metric.value == "N/A" for metric in app_test.metric)
