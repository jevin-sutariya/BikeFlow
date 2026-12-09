import json
from uuid import uuid4
from datetime import datetime, timezone


def create_event(event_type, agent_name, agent_run_id, payload):
    # Creates a standardized Kafka event
    event = {
        "schema_version": 1,
        "event_id": str(uuid4()),
        "event_type": event_type,
        "agent_name": agent_name,
        "agent_run_id": str(agent_run_id),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload
    }

    # Converts non-JSON values into serializable values
    return json.loads(json.dumps(event, default=str))