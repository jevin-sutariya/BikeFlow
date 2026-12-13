"""Tests for durable recommendation event dispatch."""

import unittest
from unittest.mock import patch
from uuid import uuid4

from coordinator.outbox import (
    publish_pending_recommendations,
    publish_pending_workflow_requests,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = rows
        self.updates = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=()):
        if query.lstrip().startswith("UPDATE"):
            self.updates.append((query, params))

    def fetchall(self):
        return self.rows


class FakeConnection:
    def __init__(self, rows):
        self.fake_cursor = FakeCursor(rows)
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def cursor(self):
        return self.fake_cursor

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


class Publisher:
    def __init__(self, delivered):
        self.delivered = delivered
        self.calls = []
        self.request_calls = []

    def publish_recommendation(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return self.delivered

    def publish_request(self, request):
        self.request_calls.append(request)
        return self.delivered


class RecommendationOutboxTests(unittest.TestCase):
    def test_request_outbox_retries_until_kafka_confirms_delivery(self):
        execution_id = uuid4()
        request = {
            "event_type": "agent_execution.requested",
            "execution_id": str(execution_id),
        }
        connection = FakeConnection([(execution_id, request)])
        publisher = Publisher(delivered=True)
        with patch(
            "coordinator.outbox.get_db_connection", return_value=connection
        ):
            published = publish_pending_workflow_requests(publisher)

        self.assertEqual(published, 1)
        self.assertEqual(publisher.request_calls, [request])
        self.assertTrue(any(
            "UPDATE workflow_request_outbox" in query
            and "status = 'published'" in query
            for query, _params in connection.fake_cursor.updates
        ))
        self.assertEqual(connection.commits, 1)

    def test_delivery_marks_outbox_row_published_with_stable_event_id(self):
        outbox_id = uuid4()
        connection = FakeConnection([
            (outbox_id, 17, "pipeline-1", uuid4(), {"recommendation_id": 17}),
        ])
        publisher = Publisher(delivered=True)
        with patch(
            "coordinator.outbox.get_db_connection", return_value=connection
        ):
            published = publish_pending_recommendations(publisher)

        self.assertEqual(published, 1)
        self.assertEqual(publisher.calls[0][1]["event_id"], str(outbox_id))
        self.assertIn("status = 'published'", connection.fake_cursor.updates[0][0])
        self.assertEqual(connection.commits, 1)
        self.assertTrue(connection.closed)

    def test_failed_delivery_stays_pending_and_records_attempt(self):
        outbox_id = uuid4()
        connection = FakeConnection([
            (outbox_id, 17, "pipeline-1", uuid4(), {"recommendation_id": 17}),
        ])
        publisher = Publisher(delivered=False)
        with patch(
            "coordinator.outbox.get_db_connection", return_value=connection
        ):
            published = publish_pending_recommendations(publisher)

        self.assertEqual(published, 0)
        self.assertIn("attempts = attempts + 1", connection.fake_cursor.updates[0][0])
        self.assertEqual(connection.commits, 1)
        self.assertEqual(connection.rollbacks, 0)


if __name__ == "__main__":
    unittest.main()
