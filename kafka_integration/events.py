"""BikeFlow Kafka Event Management.

Responsible for:
1. Creating standardized pipeline request events.
2. Creating agent and pipeline lifecycle events.
3. Generating unique event identifiers.
4. Recording event timestamps in UTC.
5. Converting event data into JSON-compatible values.
"""

import json
from uuid import uuid4
from datetime import datetime, timezone


def create_pipeline_request(pipeline_id=None):
    # Creates a pipeline execution request
    request = {
        "event_type": "pipeline.requested",
        "pipeline_id": pipeline_id or str(uuid4()),
        "requested_at": datetime.now(timezone.utc).isoformat(),
        "workflow": "demand_anomaly_recommendation"
    }

    return request


def create_event(event):
    # Creates a standardized lifecycle event
    event_data = {
        "schema_version": 1,
        "event_id": str(uuid4()),
        "emitted_at": datetime.now(timezone.utc).isoformat(),
        **event
    }

    # Converts non-JSON values into serializable values
    return json.loads(json.dumps(event_data, default=str))
