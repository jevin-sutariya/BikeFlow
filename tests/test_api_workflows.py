"""Tests for the workflow submission and status API."""

import unittest
from datetime import date
from unittest.mock import patch
from uuid import UUID, uuid4

from fastapi import HTTPException

from api.main import (
    WorkflowRequest,
    get_workflow_status,
    list_recommendations,
    retry_workflow,
    submit_workflow,
)


class FakeCursor:
    def __init__(self, rows):
        self.rows = list(rows)
        self.queries = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def execute(self, query, params=()):
        self.queries.append((query, params))

    def fetchone(self):
        return self.rows.pop(0)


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


class WorkflowApiTests(unittest.TestCase):
    def test_submit_workflow_persists_then_publishes_target_date(self):
        target_date = date(2026, 1, 22)
        execution_id = str(UUID("00000000-0000-0000-0000-000000000001"))
        connection = FakeConnection([
            (True,),
            (execution_id, target_date, "queued", 0, None, None),
        ])

        with patch("api.main.uuid4", return_value=UUID(execution_id)), patch(
            "api.main.get_db_connection", return_value=connection
        ):
            result = submit_workflow(WorkflowRequest(target_date=target_date))

        self.assertEqual(result.execution_id, execution_id)
        self.assertEqual(result.target_date, target_date)
        self.assertEqual(result.status, "queued")
        self.assertEqual(connection.commits, 1)
        self.assertTrue(connection.closed)
        self.assertIn(
            "INSERT INTO workflow_request_outbox",
            connection.fake_cursor.queries[-1][0],
        )

    def test_submit_workflow_rejects_dates_without_metrics(self):
        connection = FakeConnection([(False,)])
        with patch("api.main.get_db_connection", return_value=connection):
            with self.assertRaises(HTTPException) as raised:
                submit_workflow(WorkflowRequest(target_date=date(2026, 1, 22)))

        self.assertEqual(raised.exception.status_code, 422)
        self.assertEqual(connection.rollbacks, 1)

    def test_get_workflow_status_returns_persisted_result(self):
        execution_id = str(uuid4())
        result_summary = {"pipeline_status": "completed"}
        with patch(
            "api.main.fetch_rows",
            return_value=[(
                execution_id, date(2026, 1, 22), "completed", 2, None, result_summary
            )],
        ):
            result = get_workflow_status(execution_id)

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.attempts, 2)
        self.assertEqual(result.result_summary, result_summary)

    def test_recommendations_can_be_scoped_to_a_workflow_execution(self):
        execution_id = str(uuid4())
        with patch("api.main.fetch_rows", return_value=[]) as fetch:
            result = list_recommendations(
                execution_id=execution_id,
                status="accepted",
                priority="high",
                limit=7,
            )

        self.assertEqual(result.count, 0)
        query, params = fetch.call_args.args
        self.assertIn("recommendation_run_items", query)
        self.assertIn("ar.pipeline_id = %s", query)
        self.assertEqual(
            params,
            (execution_id, execution_id, execution_id, "accepted", "accepted",
             "high", "high", 7),
        )

    def test_retry_only_requeues_failed_workflow(self):
        execution_id = str(uuid4())
        target_date = date(2026, 1, 22)
        connection = FakeConnection([
            (execution_id, target_date, "queued", 0, None, None),
        ])
        with patch("api.main.get_db_connection", return_value=connection):
            result = retry_workflow(execution_id)

        self.assertEqual(result.status, "queued")
        self.assertIn(
            "workflow_request_outbox",
            connection.fake_cursor.queries[-1][0],
        )
        self.assertEqual(connection.commits, 1)

    def test_retry_rejects_non_failed_execution(self):
        connection = FakeConnection([None])
        with patch("api.main.get_db_connection", return_value=connection):
            with self.assertRaises(HTTPException) as raised:
                retry_workflow(str(uuid4()))

        self.assertEqual(raised.exception.status_code, 409)


if __name__ == "__main__":
    unittest.main()
