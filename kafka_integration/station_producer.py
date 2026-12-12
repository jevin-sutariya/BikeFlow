"""BikeFlow Station Activity Producer.

Responsible for:
1. Retrieving historical station activity from PostgreSQL.
2. Converting station activity records into Kafka events.
3. Publishing events using station IDs as message keys.
4. Tracking message distribution across Kafka partitions.
5. Returning publishing execution metrics.
"""

import argparse
from datetime import datetime, timezone
from uuid import uuid4

from psycopg2.extras import RealDictCursor

from database.connection import get_db_connection
from kafka_integration.producer import BikeFlowProducer
from kafka_integration.topics import STATION_ACTIVITY_TOPIC


def load_station_activity(
    limit=30,
    station_id=None,
    start_at=None,
    end_at=None,
):
    # Validates the requested batch size
    if not 1 <= limit <= 10000:
        raise ValueError("Limit must be between 1 and 10000")

    # Defines optional station activity filters
    conditions = ["TRUE"]
    params = []

    if station_id is not None:
        conditions.append("m.station_id = %s")
        params.append(station_id)

    if start_at is not None:
        conditions.append("m.bucket_start >= %s")
        params.append(start_at)

    if end_at is not None:
        conditions.append("m.bucket_start < %s")
        params.append(end_at)

    where_clause = " AND ".join(conditions)
    params.append(limit)

    # Establishes the database connection
    conn = get_db_connection()

    try:
        # Retrieves actual historical station activity
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute(
                f"""
                SELECT
                    m.metric_id,
                    m.station_id,
                    s.station_name,
                    m.bucket_start,
                    m.pickup_count,
                    m.return_count,
                    m.net_flow,
                    m.expected_pickups,
                    m.expected_returns,
                    m.forecast_method
                FROM station_hourly_metrics m
                JOIN stations s
                    ON m.station_id = s.station_id
                WHERE {where_clause}
                ORDER BY m.bucket_start DESC, m.station_id
                LIMIT %s
                """,
                tuple(params),
            )

            rows = cur.fetchall()

            # Returns records in chronological order
            return sorted(
                rows,
                key=lambda row: (
                    row["bucket_start"],
                    row["station_id"],
                ),
            )

    finally:
        # Closes the database connection
        conn.close()


def publish_station_activity(
    limit=30,
    station_id=None,
    start_at=None,
    end_at=None,
):
    # Retrieves the requested station activity
    records = load_station_activity(
        limit=limit,
        station_id=station_id,
        start_at=start_at,
        end_at=end_at,
    )

    # Identifies the current replay batch
    batch_id = str(uuid4())

    summary = {
        "batch_id": batch_id,
        "topic": STATION_ACTIVITY_TOPIC,
        "records_loaded": len(records),
        "messages_published": 0,
        "partition_distribution": {},
    }

    if not records:
        print("No station activity found.")
        return summary

    # Establishes the Kafka producer connection
    producer = BikeFlowProducer()

    try:
        for record in records:

            # Creates an event from actual station activity
            message = {
                "schema_version": 1,
                "event_id": str(uuid4()),
                "event_type": "station.activity",
                "batch_id": batch_id,
                "data_source": "historical_citibike",
                "published_at": datetime.now(
                    timezone.utc
                ).isoformat(),
                **dict(record),
            }

            # Publishes using the station ID as the message key
            metadata = producer.publish(
                topic=STATION_ACTIVITY_TOPIC,
                message=message,
                key=record["station_id"],
            )

            # Tracks successfully published messages
            summary["messages_published"] += 1

            # Tracks message distribution across partitions
            partition = metadata.partition
            distribution = summary["partition_distribution"]

            distribution[partition] = (
                distribution.get(partition, 0) + 1
            )

        return summary

    finally:
        # Closes the Kafka producer connection
        producer.close()


def parse_timestamp(value):
    # Converts an ISO timestamp into a timezone-aware value
    timestamp = datetime.fromisoformat(value)

    if timestamp.utcoffset() is None:
        raise argparse.ArgumentTypeError(
            "Timestamp must include a timezone offset"
        )

    return timestamp


if __name__ == "__main__":

    # Defines command-line arguments
    parser = argparse.ArgumentParser(
        description="Publishes historical BikeFlow station activity"
    )

    parser.add_argument("--limit", type=int, default=30)
    parser.add_argument("--station-id", type=str)
    parser.add_argument("--start-at", type=parse_timestamp)
    parser.add_argument("--end-at", type=parse_timestamp)

    args = parser.parse_args()

    if args.start_at and args.end_at:
        if args.start_at >= args.end_at:
            parser.error("start-at must be before end-at")

    # Publishes the selected station activity
    result = publish_station_activity(
        limit=args.limit,
        station_id=args.station_id,
        start_at=args.start_at,
        end_at=args.end_at,
    )

    print("\nStation Activity Publishing Summary")
    print(result)