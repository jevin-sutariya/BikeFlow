"""Dashboard behavior for recommendation confidence."""

import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("streamlit"), "Streamlit is not installed")
class DashboardTests(unittest.TestCase):
    def test_flow_only_warning_is_shown_only_for_fallback(self):
        from streamlit.testing.v1 import AppTest

        payloads = {
            "/stations": {"items": [{"station_id": "S", "station_name": "Source"}]},
            "/metrics/date-range": {"start_date": "2026-01-01", "end_date": "2026-01-01"},
            "/metrics": {"count": 1, "items": [{
                "station_id": "S", "station_name": "Source",
                "bucket_start": "2026-01-01T12:00:00Z",
                "pickup_count": 1, "return_count": 2, "net_flow": 1,
            }]},
            "/recommendations": {"items": [{
                "source_station_name": "Source", "source_station_id": "S",
                "target_station_name": "Target", "target_station_id": "T",
                "suggested_bike_count": 2, "priority_score": 30,
                "priority": "low", "status": "pending", "explanation": "estimate",
                "evidence": {"signal_basis": "historical_flow_only"},
            }]},
        }

        class Response:
            def __init__(self, value):
                self.value = value

            def raise_for_status(self):
                pass

            def json(self):
                return self.value

        def get(url, **kwargs):
            return Response(payloads[url.removeprefix("http://127.0.0.1:8000")])

        dashboard = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
        with patch.dict("os.environ", {"API_BASE_URL": "http://127.0.0.1:8000"}), \
             patch("requests.get", side_effect=get):
            app = AppTest.from_file(str(dashboard), default_timeout=20).run()
            app.button(key="view_recommendations").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(any("Lower-confidence" in item.value for item in app.warning))
            payloads["/recommendations"]["items"][0]["evidence"]["signal_basis"] = "anomaly_and_flow"
            app.run()
            self.assertFalse(any("Lower-confidence" in item.value for item in app.warning))

    def test_dashboard_starts_date_workflow_and_shows_its_status(self):
        from streamlit.testing.v1 import AppTest

        payloads = {
            "/stations": {"items": [{"station_id": "S", "station_name": "Source"}]},
            "/metrics/date-range": {
                "start_date": "2026-01-22",
                "end_date": "2026-01-22",
            },
            "/metrics": {"count": 1, "items": [{
                "station_id": "S", "station_name": "Source",
                "bucket_start": "2026-01-22T12:00:00Z",
                "pickup_count": 1, "return_count": 2, "net_flow": 1,
            }]},
            "/workflows/execution-1": {
                "execution_id": "execution-1",
                "target_date": "2026-01-22",
                "status": "completed",
                "attempts": 1,
                "error_message": None,
                "result_summary": {},
            },
            "/recommendations": {"items": []},
        }

        class Response:
            def __init__(self, value):
                self.value = value

            def raise_for_status(self):
                pass

            def json(self):
                return self.value

        def get(url, **kwargs):
            path = url.removeprefix("http://127.0.0.1:8000")
            return Response(payloads[path])

        def post(url, json, **kwargs):
            self.assertEqual(json, {"target_date": "2026-01-22"})
            return Response({
                "execution_id": "execution-1",
                "target_date": "2026-01-22",
                "status": "queued",
                "attempts": 0,
                "error_message": None,
                "result_summary": None,
            })

        dashboard = Path(__file__).resolve().parents[1] / "dashboard" / "app.py"
        with patch.dict("os.environ", {"API_BASE_URL": "http://127.0.0.1:8000"}), \
             patch("requests.get", side_effect=get), \
             patch("requests.post", side_effect=post):
            app = AppTest.from_file(str(dashboard), default_timeout=20).run()
            app.button(key="generate_recommendations").click().run()

        self.assertFalse(app.exception)
        self.assertTrue(any("Workflow completed" in item.value for item in app.success))
