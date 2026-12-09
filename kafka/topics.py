"""Idempotent topic provisioning for the BikeFlow request/event topics."""

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import AdminClient, NewTopic


def ensure_topics(bootstrap_servers: str, topic_names: list[str]) -> None:
    admin = AdminClient(
        {
            "bootstrap.servers": bootstrap_servers,
            "socket.timeout.ms": 3000,
            "request.timeout.ms": 5000,
        }
    )
    futures = admin.create_topics(
        [
            NewTopic(topic, num_partitions=1, replication_factor=1)
            for topic in sorted(set(topic_names))
        ],
        request_timeout=5,
    )
    for topic, future in futures.items():
        try:
            future.result(timeout=6)
        except KafkaException as exc:
            error = exc.args[0]
            if error.code() != KafkaError.TOPIC_ALREADY_EXISTS:
                raise
