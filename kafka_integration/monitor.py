"""BikeFlow Kafka Monitoring.

Responsible for:
1. Checking Kafka broker availability.
2. Monitoring topics, partitions and replication.
3. Retrieving consumer groups and partition assignments.
4. Monitoring committed offsets and consumer lag.
5. Retrieving recent workflow and agent events.
6. Providing monitoring information to the BikeFlow API.
"""

import json
import logging
import time
from datetime import datetime, timezone

from kafka import KafkaConsumer, TopicPartition
from kafka.admin import KafkaAdminClient

from kafka_integration.topics import (
    BOOTSTRAP_SERVERS,
    EVENT_TOPIC,
)

logger = logging.getLogger(__name__)


def create_admin_client():
    # Establishes the Kafka admin connection
    return KafkaAdminClient(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        client_id="bikeflow-monitor",
        request_timeout_ms=5000,
    )


def create_monitor_consumer():
    # Creates a read-only consumer without group membership
    return KafkaConsumer(
        bootstrap_servers=BOOTSTRAP_SERVERS,
        client_id="bikeflow-monitor-reader",
        group_id=None,
        enable_auto_commit=False,
        allow_auto_create_topics=False,
    )


def get_kafka_status():
    admin_client = None

    try:
        admin_client = create_admin_client()

        # Retrieves broker and topic metadata
        cluster = admin_client.describe_cluster()
        topics = admin_client.list_topics()

        bikeflow_topics = [
            topic for topic in topics
            if topic.startswith("bikeflow.")
        ]

        return {
            "status": "online",
            "bootstrap_servers": BOOTSTRAP_SERVERS,
            "cluster_id": cluster.get("cluster_id"),
            "broker_count": len(cluster.get("brokers", [])),
            "topic_count": len(bikeflow_topics),
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    except Exception:
        logger.exception("Could not retrieve Kafka status")

        return {
            "status": "unavailable",
            "bootstrap_servers": BOOTSTRAP_SERVERS,
            "cluster_id": None,
            "broker_count": None,
            "topic_count": None,
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    finally:
        if admin_client is not None:
            admin_client.close()


def get_kafka_topics():
    admin_client = create_admin_client()

    try:
        # Retrieves BikeFlow topics
        topic_names = sorted(
            topic for topic in admin_client.list_topics()
            if topic.startswith("bikeflow.")
        )

        descriptions = (
            admin_client.describe_topics(topic_names)
            if topic_names else []
        )

        topics = []

        for description in descriptions:
            partitions = []

            # Checks topic metadata errors
            if description["error_code"] != 0:
                raise RuntimeError(
                    f"Could not describe topic: {description['name']}"
                )

            for partition in description["partitions"]:

                # Collects partition and replication information
                partitions.append({
                    "partition": partition["partition_index"],
                    "leader": partition["leader_id"],
                    "replicas": partition["replica_nodes"],
                    "in_sync_replicas": partition["isr_nodes"],
                    "replication_factor": len(
                        partition["replica_nodes"]
                    ),
                    "offline_replicas": partition["offline_replicas"],
                    "error_code": partition["error_code"],
                })

            topics.append({
                "topic": description["name"],
                "partition_count": len(partitions),
                "partitions": partitions,
            })

        return {
            "count": len(topics),
            "total_partitions": sum(
                topic["partition_count"] for topic in topics
            ),
            "items": sorted(
                topics, key=lambda item: item["topic"]
            ),
        }

    finally:
        admin_client.close()


def get_consumer_groups():
    admin_client = create_admin_client()
    consumer = None

    try:
        # Discovers BikeFlow consumer groups
        groups = [
            group for group in admin_client.list_groups()
            if group["group_id"].startswith("bikeflow-")
            and group["protocol_type"] == "consumer"
        ]

        if not groups:
            return {"count": 0, "items": []}

        group_ids = [
            group["group_id"] for group in groups
        ]

        # Retrieves group members and committed offsets
        descriptions = admin_client.describe_groups(group_ids)
        committed_offsets = admin_client.list_group_offsets(group_ids)

        consumer = create_monitor_consumer()
        results = []

        for group in groups:
            group_id = group["group_id"]
            description = descriptions[group_id]

            if description.get("error"):
                raise RuntimeError(
                    f"Could not describe consumer group: {group_id}"
                )

            offsets = committed_offsets.get(group_id, {})
            members = []
            assigned_partitions = set()
            monitored_topics = set()

            # Collects topics with committed offsets
            for partition in offsets:
                monitored_topics.add(partition.topic)

            # Retrieves active members and assignments
            for member in description.get("members", []):
                assignments = []

                member_assignment = (
                    member.get("member_assignment") or {}
                )

                for assignment in member_assignment.get(
                    "assigned_partitions", []
                ):
                    topic = assignment["topic"]
                    monitored_topics.add(topic)

                    for partition in assignment["partitions"]:
                        topic_partition = TopicPartition(
                            topic, partition
                        )

                        assigned_partitions.add(topic_partition)

                        assignments.append({
                            "topic": topic,
                            "partition": partition,
                        })

                members.append({
                    "member_id": member["member_id"],
                    "client_id": member["client_id"],
                    "client_host": member["client_host"],
                    "assignments": assignments,
                    "partition_count": len(assignments),
                })

            # Includes committed and currently assigned partitions
            partitions = set(offsets.keys())
            partitions.update(assigned_partitions)

            # Includes remaining partitions of known topics
            for topic in monitored_topics:
                topic_partitions = consumer.partitions_for_topic(topic)

                if topic_partitions is not None:
                    for partition in topic_partitions:
                        partitions.add(
                            TopicPartition(topic, partition)
                        )

            partition_rows = []

            if partitions:
                partitions = sorted(
                    partitions,
                    key=lambda item: (item.topic, item.partition),
                )

                # Retrieves earliest and latest partition offsets
                beginning_offsets = consumer.beginning_offsets(
                    partitions,
                    timeout_ms=5000,
                )

                end_offsets = consumer.end_offsets(
                    partitions,
                    timeout_ms=5000,
                )

                for partition in partitions:
                    committed = offsets.get(partition)

                    current_offset = (
                        committed.offset
                        if committed is not None
                        and committed.offset >= 0
                        else None
                    )

                    beginning_offset = beginning_offsets.get(
                        partition
                    )

                    end_offset = end_offsets.get(partition)

                    lag = None

                    # Calculates lag for valid committed offsets
                    if (
                        current_offset is not None
                        and beginning_offset is not None
                        and end_offset is not None
                        and beginning_offset
                        <= current_offset
                        <= end_offset
                    ):
                        lag = end_offset - current_offset

                    partition_rows.append({
                        "topic": partition.topic,
                        "partition": partition.partition,
                        "beginning_offset": beginning_offset,
                        "current_offset": current_offset,
                        "end_offset": end_offset,
                        "lag": lag,
                        "assigned": partition in assigned_partitions,
                    })

            # Calculates known lag and unknown offset counts
            known_lag = sum(
                row["lag"]
                for row in partition_rows
                if row["lag"] is not None
            )

            unknown_lag_partitions = sum(
                row["lag"] is None
                for row in partition_rows
            )

            results.append({
                "group_id": group_id,
                "state": description["group_state"],
                "active_consumers": len(members),
                "assigned_partition_count": len(
                    assigned_partitions
                ),
                "total_partitions": len(partition_rows),
                "known_lag": known_lag,
                "unknown_lag_partitions": unknown_lag_partitions,
                "members": members,
                "partitions": partition_rows,
            })

        return {
            "count": len(results),
            "items": sorted(
                results, key=lambda item: item["group_id"]
            ),
        }

    finally:
        try:
            if consumer is not None:
                consumer.close()
        finally:
            admin_client.close()


def get_recent_events(limit=20):
    if not 1 <= limit <= 100:
        raise ValueError("Event limit must be between 1 and 100")

    consumer = create_monitor_consumer()

    try:
        # Retrieves partitions of the agent event topic
        partition_ids = consumer.partitions_for_topic(EVENT_TOPIC)

        if partition_ids is None:
            raise RuntimeError(
                f"Event topic unavailable: {EVENT_TOPIC}"
            )

        if not partition_ids:
            return {"count": 0, "items": [], "partial": False}

        partitions = [
            TopicPartition(EVENT_TOPIC, partition)
            for partition in sorted(partition_ids)
        ]

        # Retrieves available offset ranges
        beginning_offsets = consumer.beginning_offsets(
            partitions,
            timeout_ms=5000,
        )

        end_offsets = consumer.end_offsets(
            partitions,
            timeout_ms=5000,
        )

        active_partitions = [
            partition for partition in partitions
            if end_offsets[partition] > beginning_offsets[partition]
        ]

        if not active_partitions:
            return {"count": 0, "items": [], "partial": False}

        # Assigns partitions without joining a consumer group
        consumer.assign(active_partitions)

        # Seeks to recent offsets within each partition
        for partition in active_partitions:
            start_offset = max(
                beginning_offsets[partition],
                end_offsets[partition] - limit,
            )

            consumer.seek(partition, start_offset)

        events = []
        pending = set(active_partitions)
        deadline = time.monotonic() + 5

        # Reads recent events within the monitoring time limit
        while pending and time.monotonic() < deadline:
            records = consumer.poll(
                timeout_ms=500,
                max_records=100,
            )

            for partition, messages in records.items():
                for record in messages:

                    # Excludes messages beyond the initial snapshot
                    if record.offset >= end_offsets[partition]:
                        continue

                    try:
                        message = json.loads(
                            record.value.decode("utf-8")
                        )

                    except (UnicodeDecodeError, ValueError, AttributeError):
                        message = {
                            "event_type": "unreadable_event",
                            "raw_value": (
                                record.value.decode(
                                    "utf-8", errors="replace"
                                )
                                if record.value is not None
                                else None
                            ),
                        }

                    timestamp = (
                        datetime.fromtimestamp(
                            record.timestamp / 1000,
                            tz=timezone.utc,
                        ).isoformat()
                        if record.timestamp is not None
                        and record.timestamp >= 0
                        else None
                    )

                    events.append({
                        "topic": record.topic,
                        "partition": record.partition,
                        "offset": record.offset,
                        "timestamp": timestamp,
                        "event": message,
                    })

                    if record.offset + 1 >= end_offsets[partition]:
                        pending.discard(partition)

        # Sorts events by Kafka timestamp
        events.sort(
            key=lambda event: (
                event["timestamp"] or "",
                event["partition"],
                event["offset"],
            ),
            reverse=True,
        )

        events = events[:limit]

        return {
            "count": len(events),
            "items": events,
            "partial": bool(pending),
        }

    finally:
        consumer.close()


if __name__ == "__main__":

    print("\nKafka Status:")
    print(json.dumps(get_kafka_status(), indent=2))

    print("\nKafka Topics:")
    print(json.dumps(get_kafka_topics(), indent=2))

    print("\nConsumer Groups:")
    print(json.dumps(get_consumer_groups(), indent=2))

    print("\nRecent Kafka Events:")
    print(json.dumps(get_recent_events(), indent=2))