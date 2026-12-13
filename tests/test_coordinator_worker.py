"""Tests for coordinator execution retries."""

import unittest
from datetime import date
from unittest.mock import patch
from uuid import uuid4

from coordinator.worker import _process_tracked_execution


class FakeCursor:
    def __init__(self):
        self.query = ""
        self.params = ()
        self.updated_attempts = []
        self.final_status = None

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=()):
        self.query = query
        self.params = params
        if "pg_try_advisory_lock" in query:
            self.lock_claimed = True
        elif "SET status = 'running'" in query:
            self.claim = ("workflow", date(2026, 1, 22), 1)
        elif "SET attempts = attempts + 1" in query:
            self.updated_attempts.append(params)
            self.retry_attempt = (2,)
        elif "SET status = %s, result_summary" in query:
            self.final_status = params[0]

    def fetchone(self):
        if "pg_try_advisory_lock" in self.query:
            return (self.lock_claimed,)
        if "RETURNING execution_type" in self.query:
            return self.claim
        if "RETURNING attempts" in self.query:
            return self.retry_attempt
        return None


class FakeConnection:
    def __init__(self):
        self.fake_cursor = FakeCursor()

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        pass

    def close(self):
        pass


class EventRecorder:
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)


class CoordinatorWorkerTests(unittest.TestCase):
    def test_workflow_retries_once_and_records_success(self):
        connection = FakeConnection()
        publisher = EventRecorder()

        class Graph:
            def __init__(self):
                self.calls = []

            def invoke(self, state):
                self.calls.append(state)
                if len(self.calls) == 1:
                    return {
                        **state,
                        "pipeline_status": "failed",
                        "pipeline_error": "temporary database error",
                        "failed_stage": "anomaly",
                    }
                return {
                    **state,
                    "pipeline_status": "completed",
                    "recommendation_result": {"recommendations_created": 1},
                }

        graph = Graph()
        request = {
            "execution_id": str(uuid4()),
            "execution_type": "workflow",
            "target_date": "2026-01-22",
        }
        with patch("coordinator.worker.get_db_connection", return_value=connection):
            _process_tracked_execution(request, graph, publisher)

        self.assertEqual(len(graph.calls), 2)
        self.assertEqual(graph.calls[0]["target_date"], date(2026, 1, 22))
        self.assertEqual(
            [event["event_type"] for event in publisher.events],
            ["agent_execution.retrying", "agent_execution.completed"],
        )
        self.assertEqual(publisher.events[0]["attempt"], 2)
        self.assertEqual(connection.fake_cursor.final_status, "completed")


if __name__ == "__main__":
    unittest.main()
