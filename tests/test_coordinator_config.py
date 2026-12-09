from types import SimpleNamespace

from coordinator import agent_execution


def test_demand_agent_receives_config(monkeypatch):
    demand_config = object()
    monkeypatch.setattr(
        "config.get_config", lambda: SimpleNamespace(demand=demand_config)
    )
    agent_args = []

    class FakeDemandAgent:
        def __init__(self, config):
            agent_args.append(config)

        def run(self, _conn):
            return {}

    monkeypatch.setattr(
        "agents.demand.agent.DemandAnalysisAgent", FakeDemandAgent
    )
    monkeypatch.setattr(
        agent_execution,
        "execute_tracked_agent",
        lambda _name, execute: execute(None, None),
    )

    agent_execution.execute_demand_agent()

    assert agent_args == [demand_config]


def test_anomaly_agent_receives_config(monkeypatch):
    anomaly_config = object()
    monkeypatch.setattr(
        "config.get_config", lambda: SimpleNamespace(anomaly=anomaly_config)
    )
    agent_args = []

    class FakeAnomalyAgent:
        def __init__(self, config):
            agent_args.append(config)

        def run(self, _conn, _run_id):
            return {}

    monkeypatch.setattr(
        "agents.anomaly.agent.AnomalyDetectionAgent", FakeAnomalyAgent
    )
    monkeypatch.setattr(
        agent_execution,
        "execute_tracked_agent",
        lambda _name, execute: execute(None, None),
    )

    agent_execution.execute_anomaly_agent()

    assert agent_args == [anomaly_config]
