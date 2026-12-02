
import os
from pathlib import Path

import pyarrow.dataset as ds
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv

load_dotenv(override=True)

DB_CONFIG = {
    "host": os.getenv("POSTGRES_HOST", "127.0.0.1"),
    "port": os.getenv("POSTGRES_PORT", "5432"),
    "dbname": os.getenv("POSTGRES_DB", "bikeflow"),
    "user": os.getenv("POSTGRES_USER", "postgres"),
    "password": os.getenv("POSTGRES_PASSWORD"),
}

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "processed"

BATCH_SIZE = 1000


def load_stations(conn):
    path = DATA_DIR / "stations"

    if not path.exists():
        raise FileNotFoundError(f"Missing: {path}")

    dataset = ds.dataset(str(path), format="parquet")
    count = 0

    with conn.cursor() as cur:
        for batch in dataset.to_batches(batch_size=BATCH_SIZE):
            records = []

            for row in batch.to_pylist():
                if row["station_id"] is None:
                    continue

                records.append((
                    row["station_id"],
                    row["station_name"],
                    row["latitude"],
                    row["longitude"]
                ))

            if records:
                execute_values(
                    cur,
                    """
                    INSERT INTO stations (
                        station_id, station_name, latitude, longitude
                    )
                    VALUES %s
                    ON CONFLICT (station_id)
                    DO UPDATE SET
                        station_name = COALESCE(
                            EXCLUDED.station_name, stations.station_name
                        ),
                        latitude = COALESCE(
                            EXCLUDED.latitude, stations.latitude
                        ),
                        longitude = COALESCE(
                            EXCLUDED.longitude, stations.longitude
                        ),
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    records
                )
                count += len(records)

    conn.commit()
    print(f"Stations processed: {count}")


def load_hourly_metrics(conn):
    path = DATA_DIR / "hourly_metrics"

    if not path.exists():
        raise FileNotFoundError(f"Missing: {path}")

    dataset = ds.dataset(str(path), format="parquet")
    count = 0

    with conn.cursor() as cur:
        for batch in dataset.to_batches(batch_size=BATCH_SIZE):
            records = []

            for row in batch.to_pylist():
                if row["station_id"] is None or row["bucket_start"] is None:
                    continue

                records.append((
                    row["station_id"],
                    row["bucket_start"],
                    row["pickup_count"],
                    row["return_count"],
                    row["net_flow"]
                ))

            if records:
                execute_values(
                    cur,
                    """
                    INSERT INTO station_hourly_metrics (
                        station_id,
                        bucket_start,
                        pickup_count,
                        return_count,
                        net_flow
                    )
                    VALUES %s
                    ON CONFLICT (station_id, bucket_start)
                    DO UPDATE SET
                        pickup_count = EXCLUDED.pickup_count,
                        return_count = EXCLUDED.return_count,
                        net_flow = EXCLUDED.net_flow
                    """,
                    records
                )
                count += len(records)

    conn.commit()
    print(f"Hourly metrics processed: {count}")


def main():
    conn = psycopg2.connect(**DB_CONFIG)

    try:
        print("Connected to BikeFlow database.")

        load_stations(conn)
        load_hourly_metrics(conn)

        print("Database loading completed!")

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    main()
