"""Database integration checks; set BIKEFLOW_TEST_DATABASE_DSN to an empty test DB."""

import os
from pathlib import Path
from datetime import date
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
                                + %s * interval '168 hours', %s, %s, %s)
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
            cur.execute(
                "CREATE TABLE agent_runs (agent_run_id UUID PRIMARY KEY, agent_name TEXT)"
            )
            cur.execute(
                "CREATE TABLE recommendations (recommendation_id BIGINT PRIMARY KEY)"
            )
            cur.execute(migration)
            cur.execute(migration)
            cur.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = current_schema() "
                "AND table_name IN ('anomaly_lifecycles', 'agent_executions', "
                "'recommendation_outbox', 'workflow_request_outbox', "
                "'recommendation_run_items') "
                "ORDER BY table_name"
            )
            self.assertEqual(cur.fetchall(), [
                ("agent_executions",),
                ("anomaly_lifecycles",),
                ("recommendation_outbox",),
                ("recommendation_run_items",),
                ("workflow_request_outbox",),
            ])
            cur.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = current_schema() "
                "AND table_name = 'station_hourly_metrics' "
                "AND column_name = 'baseline_confidence'"
            )
            self.assertEqual(cur.fetchone(), ("baseline_confidence",))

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
            target_date = date(2026, 1, 22)
            second = graph.invoke({
                "pipeline_id": "integration-2",
                "target_date": target_date,
            })
            self.assertEqual(second["pipeline_status"], "completed", second)
            third = graph.invoke({
                "pipeline_id": "integration-3",
                "target_date": target_date,
            })
            self.assertEqual(third["pipeline_status"], "completed", third)
            self.assertEqual(third["recommendation_result"]["recommendations_created"], 0)
            self.assertEqual(
                third["recommendation_result"]["recommendations"][0][
                    "recommendation_id"
                ],
                second["recommendation_result"]["recommendations"][0][
                    "recommendation_id"
                ],
            )
        anomaly_id = second["anomaly_result"]["agent_run_id"]
        recommendation = second["recommendation_result"]
        self.assertEqual(recommendation["target_date"], target_date)
        self.assertEqual(recommendation["snapshot_time"].date(), target_date)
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
                "SELECT COUNT(*) FROM recommendation_outbox "
                "WHERE pipeline_id = 'integration-2' AND status = 'pending'"
            )
            self.assertEqual(cur.fetchone()[0], 1)
            cur.execute(
                "SELECT COUNT(*) FROM recommendation_run_items "
                "WHERE agent_run_id = %s",
                (third["recommendation_result"]["agent_run_id"],),
            )
            self.assertEqual(cur.fetchone()[0], 1)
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

    def test_sparse_and_missing_history_complete_with_low_confidence_flow(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO stations (station_id, latitude, longitude)
                VALUES
                    ('fallback-source', 40.7000, -73.9900),
                    ('fallback-target', 40.7010, -73.9900),
                    ('no-history-source', 40.7000, -73.9900),
                    ('no-history-target', 40.7010, -73.9900)
                """
            )
            cur.execute(
                """
                INSERT INTO station_hourly_metrics
                    (station_id, bucket_start, pickup_count, return_count, net_flow)
                VALUES
                    ('fallback-source', '2026-01-29 12:00:00+00', 2, 10, 8),
                    ('fallback-source', '2026-01-30 12:00:00+00', 2, 10, 8),
                    ('fallback-target', '2026-01-29 12:00:00+00', 10, 2, -8),
                    ('fallback-target', '2026-01-30 12:00:00+00', 10, 2, -8),
                    ('fallback-source', '2026-02-01 12:00:00+00', 0, 20, 20),
                    ('fallback-target', '2026-02-01 12:00:00+00', 20, 0, -20),
                    ('no-history-source', '2026-02-02 12:00:00+00', 0, 20, 20),
                    ('no-history-target', '2026-02-02 12:00:00+00', 20, 0, -20)
                """
            )

        config = ConfigManager()
        config.demand.time_zone = "UTC"
        config.anomaly.time_zone = "UTC"
        config.recommendation.time_zone = "UTC"
        config.recommendation.min_snapshot_stations = 2
        config.recommendation.max_distance_km = 2
        with patch("coordinator.agent_execution.get_config", return_value=config), patch(
            "coordinator.agent_execution.get_db_connection", self.connect
        ):
            graph = build_bikeflow_graph()
            sparse_history = graph.invoke({
                "pipeline_id": "sparse-history-fallback",
                "target_date": date(2026, 2, 1),
            })
            no_history = graph.invoke({
                "pipeline_id": "no-history-fallback",
                "target_date": date(2026, 2, 2),
            })

        self.assertEqual(sparse_history["pipeline_status"], "completed")
        self.assertEqual(
            sparse_history["demand_result"]["baseline_fallback_counts"][
                "same_station_hour_history"
            ],
            2,
        )
        self.assertEqual(
            sparse_history["anomaly_result"]["total_metrics_evaluated"], 0
        )
        self.assertEqual(
            sparse_history["recommendation_result"]["signal_basis"],
            "historical_flow_only",
        )
        self.assertEqual(
            sparse_history["recommendation_result"]["baseline_confidence"], "low"
        )
        self.assertEqual(
            sparse_history["recommendation_result"]["recommendations_created"], 1
        )

        self.assertEqual(no_history["pipeline_status"], "completed")
        self.assertEqual(no_history["demand_result"]["records_updated"], 0)
        self.assertEqual(
            no_history["demand_result"]["baseline_fallback_counts"]["no_prior_history"],
            2,
        )
        self.assertEqual(
            no_history["recommendation_result"]["signal_basis"],
            "historical_flow_only",
        )
        self.assertEqual(
            no_history["recommendation_result"]["baseline_confidence"], "low"
        )
        self.assertEqual(
            no_history["recommendation_result"]["recommendations_created"], 1
        )

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                """
                SELECT baseline_confidence, expected_pickups, expected_returns
                FROM station_hourly_metrics
                WHERE station_id = 'fallback-source'
                  AND bucket_start = '2026-02-01 12:00:00+00'
                """
            )
            self.assertEqual(cur.fetchone(), ("low", 2.0, 10.0))
            cur.execute(
                """
                SELECT evidence->>'baseline_confidence',
                       evidence->'source'->>'baseline_confidence',
                       evidence->'target'->>'baseline_confidence'
                FROM recommendations
                WHERE source_station_id = 'no-history-source'
                  AND target_station_id = 'no-history-target'
                """
            )
            self.assertEqual(cur.fetchone(), ("low", "none", "none"))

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

    def test_completed_agent_stage_is_reused_on_workflow_retry(self):
        operation_calls = []

        def operation(_conn, _run_id):
            operation_calls.append(1)
            return {"records_processed": 3}

        with patch("coordinator.agent_execution.get_db_connection", self.connect):
            first = execute_tracked_agent(
                "demand", operation, pipeline_id="retry-cache-test"
            )
            second = execute_tracked_agent(
                "demand", operation, pipeline_id="retry-cache-test"
            )

        self.assertEqual(operation_calls, [1])
        self.assertEqual(first, second)
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM agent_runs "
                "WHERE pipeline_id = 'retry-cache-test' AND agent_name = 'demand'"
            )
            self.assertEqual(cur.fetchone()[0], 1)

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
        self.assertEqual(
            [event["event_type"] for event in publisher.events],
            ["agent_execution.retrying", "agent_execution.failed"],
        )
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT status, attempts, error_message, result_summary->>'failed_stage' "
                "FROM agent_executions WHERE execution_id = %s",
                (str(execution_id),),
            )
            self.assertEqual(
                cur.fetchone(), ("failed", 2, "failed test stage", "anomaly")
            )

    def test_z_auto_agents_and_labeled_flow_only_fallback(self):
        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "INSERT INTO stations (station_id, latitude, longitude) "
                "VALUES ('auto-source', 40.7, -73.99), ('auto-target', 40.701, -73.99)"
            )
            for station in ("auto-source", "auto-target"):
                for week in range(23):
                    base = 9 + week % 3
                    pickups = 40 if station == "auto-target" and week == 22 else base
                    returns = 40 if station == "auto-source" and week == 22 else base
                    cur.execute(
                        """
                        INSERT INTO station_hourly_metrics
                            (station_id, bucket_start, pickup_count, return_count, net_flow)
                        VALUES (%s, '2026-01-01 12:00:00+00'::timestamptz
                                + %s * interval '168 hours', %s, %s, %s)
                        """,
                        (station, week, pickups, returns, returns - pickups),
                    )

        config = ConfigManager()
        config.demand.forecasting_algorithm = "auto"
        config.demand.time_zone = "UTC"
        config.anomaly.anomaly_algorithm = "dynamic"
        config.anomaly.time_zone = "UTC"
        config.recommendation.recommendation_strategy = "auto"
        config.recommendation.time_zone = "UTC"
        config.recommendation.min_snapshot_stations = 2
        config.recommendation.max_distance_km = 0.01
        with patch("coordinator.agent_execution.get_config", return_value=config), patch(
            "coordinator.agent_execution.get_db_connection", self.connect
        ):
            graph = build_bikeflow_graph()
            dynamic = graph.invoke({"pipeline_id": "auto-dynamic"})
            self.assertEqual(dynamic["pipeline_status"], "completed", dynamic)
            self.assertEqual(set(dynamic["demand_result"]["algorithm_distribution"]),
                             {"historical_mean", "rolling_average", "ewma"})
            self.assertEqual(set(dynamic["anomaly_result"]["algorithm_distribution"]),
                             {"relative_deviation", "z_score", "mad"})
            self.assertEqual(dynamic["recommendation_result"]["signal_basis"], "anomaly_and_flow")

            config.anomaly.anomaly_algorithm = "relative_deviation"
            config.anomaly.min_absolute_difference = 1000
            config.recommendation.max_distance_km = 2.0
            fallback = graph.invoke({"pipeline_id": "auto-fallback"})
            self.assertEqual(fallback["pipeline_status"], "completed", fallback)
            result = fallback["recommendation_result"]
            self.assertEqual(result["recommendations_created"], 1)
            self.assertEqual(result["selection_strategy"], "nearest_surplus")
            self.assertEqual(result["signal_basis"], "historical_flow_only")

        with self.connect() as conn, conn.cursor() as cur:
            cur.execute(
                "SELECT evidence, explanation FROM recommendations WHERE agent_run_id = %s",
                (result["agent_run_id"],),
            )
            evidence, explanation = cur.fetchone()
            self.assertEqual(evidence["signal_basis"], "historical_flow_only")
            self.assertIn("Lower-confidence", explanation)
            self.assertIn("not been verified", explanation)
