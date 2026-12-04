"""Kafka event publisher used by the LangGraph coordinator."""

from __future__ import annotations

import json
import logging
import os
import uuid
from datetime import datetime, timezone
from typing import Any

from confluent_kafka import Producer

logger = logging.getLogger(__name__)


class KafkaEventPublisher:
    """Publish workflow lifecycle events; database rows remain authoritative."""

    def __init__(self):
        self.topic = os.getenv("KAFKA_EVENT_TOPIC", "bikeflow.agent.events")
        self.producer = Producer({
            "bootstrap.servers": os.getenv(
                "KAFKA_BOOTSTRAP_SERVERS", "localhost:9092"
            ),
            "client.id": "bikeflow-langgraph-coordinator",
            "acks": "all",
            "enable.idempotence": True,
            "message.timeout.ms": 10000,
        })

    def publish(self, event: dict[str, Any]) -> bool:
        payload = {
            "event_id": str(uuid.uuid4()),
            "emitted_at": datetime.now(timezone.utc).isoformat(),
            **event,
        }
        failures: list[str] = []

        def on_delivery(error, _message):
            if error is not None:
                failures.append(str(error))

        try:
            key = str(payload.get("pipeline_id") or payload.get("agent_run_id") or "bikeflow")
            self.producer.produce(
                self.topic,
                key=key,
                value=json.dumps(payload, default=str),
                callback=on_delivery,
            )
            self.producer.poll(0)
            remaining = self.producer.flush(10)
            if remaining:
                logger.warning("Kafka event flush timed out; %s message(s) remain", remaining)
                return False
            if failures:
                logger.warning("Kafka event delivery failed: %s", "; ".join(failures))
                return False
            return True
        except Exception:
            # Event publication is best-effort: agent_runs/PostgreSQL is the
            # source of truth, and a broker telemetry outage must not turn a
            # committed database stage into an apparent agent failure.
            logger.exception("Could not publish BikeFlow Kafka event")
            return False

    def close(self) -> None:
        remaining = self.producer.flush(5)
        if remaining:
            logger.warning("Kafka producer closed with %s queued message(s)", remaining)
