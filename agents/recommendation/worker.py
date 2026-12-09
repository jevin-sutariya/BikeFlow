"""Standalone worker entry point for the BikeFlow Recommendation Agent."""

import json
import sys
import traceback

from coordinator.agent_execution import execute_recommendation_agent


def main() -> None:
    try:
        result = execute_recommendation_agent()
        print("Recommendation Agent completed successfully.", flush=True)
        print(json.dumps(result, indent=4, default=str), flush=True)
    except Exception as exc:
        print(
            f"Recommendation Agent failed: {exc}",
            file=sys.stderr,
            flush=True,
        )
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
