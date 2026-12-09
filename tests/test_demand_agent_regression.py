from datetime import datetime, timedelta, timezone

import pytest

from agents.demand.agent import DemandAnalysisAgent


def test_group_queries_station_and_time_in_sql_parameter_order():
    class Cursor:
        def __init__(self):
            self.calls = []

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def execute(self, query, params):
            self.calls.append((query, params))

        def fetchall(self):
            start = datetime(2025, 1, 5, 10, tzinfo=timezone.utc)
            return [(i, start + timedelta(days=7 * i), i + 2, 1) for i in range(4)]

    class Connection:
        def __init__(self):
            self.cur = Cursor()

        def cursor(self):
            return self.cur

        def commit(self):
            pass

    conn = Connection()
    metrics = {"records_updated": 0, "records_skipped": 0, "algorithm_distribution": {}}
    DemandAnalysisAgent({"time_zone": "UTC"})._process_group(
        conn, "audit-station", 0, 10, 4, metrics
    )
    assert conn.cur.calls[0][1] == ("audit-station", "UTC", 0, "UTC", 10)
    assert conn.cur.calls[1][1][:2] == (3.0, 1.0)
    assert metrics["records_updated"] == 1


def test_group_failure_is_not_reported_as_success(monkeypatch):
    class Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            pass

        def execute(self, *_args):
            pass

        def fetchone(self):
            return (1, None, None)

        def fetchall(self):
            return [("station", 0, 10, 1)]

    class Connection:
        def cursor(self):
            return Cursor()

    agent = DemandAnalysisAgent({})
    def fail(*_args):
        raise ValueError("group failed")

    monkeypatch.setattr(agent, "_process_group", fail)
    with pytest.raises(ValueError, match="group failed"):
        agent.run(Connection())
