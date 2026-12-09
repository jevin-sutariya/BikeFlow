"""Unit tests for BikeFlow's LangGraph pipeline coordination."""

import unittest

from coordinator.graph import build_bikeflow_graph


class EventRecorder:
    def __init__(self):
        self.events = []

    def publish(self, event):
        self.events.append(event)
        return True


class BikeFlowGraphTests(unittest.TestCase):
    def test_runs_agents_in_order_and_passes_current_anomaly_run(self):
        calls = []
        publisher = EventRecorder()

        def demand_runner(*, pipeline_id):
            calls.append(("demand", pipeline_id))
            return {"agent_run_id": "demand-1"}

        def anomaly_runner(*, pipeline_id):
            calls.append(("anomaly", pipeline_id))
            return {"agent_run_id": "anomaly-1"}

        def recommendation_runner(*, pipeline_id, anomaly_run_id):
            calls.append(("recommendation", pipeline_id, anomaly_run_id))
            return {
                "agent_run_id": "recommendation-1",
                "recommendations_created": 4,
            }

        graph = build_bikeflow_graph(
            publisher,
            {
                "demand": demand_runner,
                "anomaly": anomaly_runner,
                "recommendation": recommendation_runner,
            },
        )
        result = graph.invoke({
            "pipeline_id": "pipeline-1",
            "requested_at": "2026-12-09T00:00:00Z",
        })

        self.assertEqual(
            calls,
            [
                ("demand", "pipeline-1"),
                ("anomaly", "pipeline-1"),
                ("recommendation", "pipeline-1", "anomaly-1"),
            ],
        )
        self.assertEqual(result["pipeline_status"], "completed")
        self.assertEqual(
            result["recommendation_result"]["agent_run_id"],
            "recommendation-1",
        )
        self.assertEqual(publisher.events[-1]["event_type"], "pipeline.completed")

    def test_failed_stage_routes_to_terminal_failure_without_later_agents(self):
        calls = []
        publisher = EventRecorder()

        def demand_runner(*, pipeline_id):
            calls.append("demand")
            return {"agent_run_id": "demand-1"}

        def anomaly_runner(*, pipeline_id):
            calls.append("anomaly")
            raise RuntimeError("anomaly data unavailable")

        def recommendation_runner(*, pipeline_id, anomaly_run_id):
            calls.append("recommendation")
            return {"agent_run_id": "recommendation-1"}

        graph = build_bikeflow_graph(
            publisher,
            {
                "demand": demand_runner,
                "anomaly": anomaly_runner,
                "recommendation": recommendation_runner,
            },
        )
        result = graph.invoke({"pipeline_id": "pipeline-2"})

        self.assertEqual(calls, ["demand", "anomaly"])
        self.assertEqual(result["pipeline_status"], "failed")
        self.assertEqual(result["failed_stage"], "anomaly")
        self.assertEqual(result["pipeline_error"], "anomaly data unavailable")
        self.assertEqual(
            [event["event_type"] for event in publisher.events[-2:]],
            ["agent.failed", "pipeline.failed"],
        )


if __name__ == "__main__":
    unittest.main()
