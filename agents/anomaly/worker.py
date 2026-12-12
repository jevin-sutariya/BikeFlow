"""Standalone entry point for the BikeFlow Anomaly Agent."""

import json

from coordinator.agent_execution import execute_anomaly_agent


def main() -> None:
    print(json.dumps(execute_anomaly_agent(), indent=4, default=str))


if __name__ == "__main__":
    main()
