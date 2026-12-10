"""Database integration checks; set BIKEFLOW_TEST_DATABASE_DSN to an empty test DB."""

import os
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

import psycopg2
from psycopg2 import sql

from config.manager import ConfigManager
from coordinator.agent_execution import execute_recommendation_agent, execute_tracked_agent
from coordinator.graph import build_bikeflow_graph
from coordinator.worker import _process_tracked_execution


DSN = os.getenv("BIKEFLOW_TEST_DATABASE_DSN")


@skipUnless(DSN, "requires an isolated empty PostgreSQL test database")
class WorkflowDatabaseTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.connect = staticmethod(lambda: psycopg2.connect(DSN))
        with cls.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = current_schema() AND table_type = 'BASE TABLE'"
            )
            if cur.fetchone()[0]:
                raise RuntimeError("The workflow database tests require an empty database")
            cur.execute(
                (Path(__file__).resolve().parents[1] / "database" / "schema.sql").read_text()
            )
            # The migration must also be safe when the base schema already exists.
            cur.execute(
                (Path(__file__).resolve().parents[1] / "database" / "workflow_migration.sql").read_text()
            )
            cur.execute(
                """
                INSERT INTO stations (station_id, latitude, longitude)
                VALUES ('source', 40.7000, -73.9900), ('target', 40.7010, -73.9900)
                """
            )
            for station in ("source", "target"):
                for week in range(4):
                    pickups = 20 if station == "target" and week == 3 else 10
                    returns = 20 if station == "source" and week == 3 else 10
                    cur.execute(
                        """
                        INSERT INTO station_hourly_metrics
                            (station_id, bucket_start, pickup_count, return_count, net_flow)
                        VALUES (%s, '2026-01-01 12:00:00+00'::timestamptz
                                + %s * interval '7 days', %s, %s, %s)
                        """,
                        (station, week, pickups, returns, returns - pickups),
                    )

    def test_migration_adds_tables_to_an_existing_schema(self):
        migration = (
            Path(__file__).resolve().parents[1] / "database" / "workflow_migration.sql"
        ).read_text()
        with self.connect() as conn, conn.cursor() as cur:
            schema = sql.Identifier(f"workflow_migration_{uuid4().hex}")
            cur.execute(sql.SQL("CREATE SCHEMA {}").format(schema))
            cur.execute(sql.SQL("SET LOCAL search_path TO {}").format(schema))
            cur.execute("CREATE TABLE stations (station_id TEXT PRIMARY KEY)")
            cur.execute("CREATE TABLE station_hourly_metrics (metric_id BIGINT PRIMARY KEY)")
            cur.execute(migration)
            cur.execute(migration)
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema() "
                "AND table_name IN ('anomaly_lifecycles', 'agent_executions') "
                "ORDER BY table_name"
            )
            self.assertEqual(cur.fetchall(), [("agent_executions",), ("anomaly_lifecycles",)])

    def test_graph_uses_same_anomaly_run_and_persists_results(self):
        config = ConfigManager()
        config.recommendation.min_snapshot_stations = 2
        config.recommendation.max_distance_km = 0.01
        with patch("coordinator.agent_execution.get_config", return_value=config), patch(
            "coordinator.agent_execution.get_db_connection", self.connect
        ):
            graph = build_bikeflow_graph()
            first = graph.invoke({"pipeline_id": "integration-1"})
            self.assertEqual(first["pipeline_status"], "completed", first)
            self.assertEqual(first["recommendation_result"]["recommendations_created"], 0)
            config.recommendation.max_distance_km = 2.0
            second = graph.invoke({"pipeline_id": "integration-2"})
            self.assertEqual(second["pipeline_status"], "completed", second)
        anomaly_id = second["anomaly_result"]["agent_run_id"]
        recommendation = second["recommendation_result"]
        self.assertEqual(recommendation["anomaly_run_id"], anomaly_id)
        self.assertEqual(recommendation["upstream_run_ids"], {"anomaly": anomaly_id})
        self.assertEqual(recommendation["recommendations_created"], 1)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT anomaly_type, observed_value, expected_value, severity "
                "FROM station_anomalies WHERE agent_run_id = %s ORDER BY anomaly_type",
                (anomaly_id,),
            )
            self.assertEqual(cur.fetchall(), [
                ("pickup_spike", 20.0, 10.0, "medium"),
                ("return_spike", 20.0, 10.0, "medium"),
            ])
            cur.execute(
                "SELECT status, result_summary->>'pipeline_id' FROM agent_runs "
                "WHERE agent_run_id = %s",
                (recommendation["agent_run_id"],),
            )
            self.assertEqual(cur.fetchone(), ("completed", "integration-2"))
            cur.execute(
                "INSERT INTO agent_runs (agent_name, status, completed_at) "
                "VALUES ('anomaly', 'completed', CURRENT_TIMESTAMP + interval '1 minute') "
                "RETURNING agent_run_id"
            )
            newer_anomaly_id = str(cur.fetchone()[0])

        with patch("coordinator.agent_execution.get_config", return_value=config), patch(
            "coordinator.agent_execution.get_db_connection", self.connect
        ):
            explicit = execute_recommendation_agent(
                pipeline_id="integration-explicit", anomaly_run_id=anomaly_id
            )
            self.assertEqual(explicit["anomaly_run_id"], anomaly_id)
            self.assertNotEqual(explicit["anomaly_run_id"], newer_anomaly_id)
            with self.assertRaisesRegex(ValueError, "not completed"):
                execute_recommendation_agent(anomaly_run_id=str(uuid4()))
            config.recommendation.enable_live_status = True
            with self.assertRaisesRegex(ValueError, "not supported"):
                execute_recommendation_agent()

    def test_failed_agent_rolls_back_output_and_records_context(self):
        def fail(conn, _run_id):
            with conn.cursor() as cur:
                cur.execute("INSERT INTO stations (station_id) VALUES ('rollback-test')")
            raise ValueError("intentional failure")

        with patch("coordinator.agent_execution.get_db_connection", self.connect):
            with self.assertRaisesRegex(ValueError, "intentional failure"):
                execute_tracked_agent("demand", fail, pipeline_id="failure-test")
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM stations WHERE station_id = 'rollback-test'")
            self.assertEqual(cur.fetchone()[0], 0)
            cur.execute(
                "SELECT status, error_message, result_summary->>'pipeline_id' "
                "FROM agent_runs WHERE result_summary->>'pipeline_id' = 'failure-test'"
            )
            self.assertEqual(cur.fetchone(), ("failed", "intentional failure", "failure-test"))

    def test_tracked_workflow_failure_is_not_marked_completed(self):
        execution_id = uuid4()
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO agent_executions (execution_id, execution_type) VALUES (%s, 'workflow')",
                (str(execution_id),),
            )

        class Graph:
            def invoke(self, state):
                return {**state, "pipeline_status": "failed", "failed_stage": "anomaly",
                        "pipeline_error": "failed test stage"}

        class Publisher:
            def __init__(self):
                self.events = []

            def publish(self, event):
                self.events.append(event)

        publisher = Publisher()
        with patch("coordinator.worker.get_db_connection", self.connect):
            _process_tracked_execution(
                {"execution_id": str(execution_id), "execution_type": "workflow"},
                Graph(), publisher,
            )
        self.assertEqual(publisher.events[0]["event_type"], "agent_execution.failed")
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT status, error_message, result_summary->>'failed_stage' "
                "FROM agent_executions WHERE execution_id = %s",
                (str(execution_id),),
            )
            self.assertEqual(cur.fetchone(), ("failed", "failed test stage", "anomaly"))
