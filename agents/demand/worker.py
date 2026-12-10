"""Standalone entry point for the BikeFlow Demand Agent."""

import json

from coordinator.agent_execution import execute_demand_agent


def run_demand_worker():
    return execute_demand_agent()


if __name__ == "__main__":
    print(json.dumps(run_demand_worker(), indent=4, default=str))
