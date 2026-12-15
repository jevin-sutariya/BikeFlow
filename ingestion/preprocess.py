import os
import zipfile
from pathlib import Path
from pyspark.sql import SparkSession
from pyspark.sql.functions import (
    col, window, to_timestamp, unix_timestamp,
    sum, when, lit, first
)
import logging


os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"

logger = logging.getLogger(__name__)

def create_spark_session():
    """
    Create a Spark session.

    The Spark master URL is supplied by spark-submit.
    This allows the same code to run on a local Spark
    installation or a standalone Spark cluster.
    """

    spark = (
        SparkSession.builder
        .appName("BikeFlow-Preprocessing")
        .config(
            "spark.sql.session.timeZone",
            "America/New_York"
        )
        .config(
            "spark.sql.shuffle.partitions",
            "8"
        )
        .getOrCreate()
    )

    logger.info("Spark application started")
    logger.info("Spark master: %s", spark.sparkContext.master)
    logger.info("Spark application ID: %s", spark.sparkContext.applicationId)

    return spark

spark = create_spark_session()

spark.sparkContext.setLogLevel("WARN")

# Resolve paths relative to the BikeFlow project folder
PROJECT_ROOT =  Path("/app")
DATA_DIR = PROJECT_ROOT / "data"

RAW_DIR = DATA_DIR / "raw"
EXTRACTED_DIR = DATA_DIR / "extracted"
OUTPUT_DIR = DATA_DIR / "processed"

EXTRACTED_DIR.mkdir(parents=True, exist_ok=True)
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    
# Extract ZIP files (skip files that already exist)
for zip_path in RAW_DIR.glob("*.zip"):
    with zipfile.ZipFile(zip_path, "r") as zip_ref:
        for file_name in zip_ref.namelist():
            if file_name.lower().endswith(".csv"):
                output_path = EXTRACTED_DIR / Path(file_name).name

                if not output_path.exists():
                    with zip_ref.open(file_name) as source:
                        output_path.write_bytes(source.read())

print("ZIP extraction completed.")

# Find actual CSV files using Python, not a Spark wildcard
csv_files = sorted(EXTRACTED_DIR.glob("*.csv"))

if not csv_files:
    raise FileNotFoundError(
        f"No CSV files found in: {EXTRACTED_DIR}"
    )

print(f"Found {len(csv_files)} CSV files:")
for file in csv_files:
    print(file)

# Read the explicit absolute file paths
df = (
    spark.read
    .option("header", "true")
    .option("inferSchema", "true")
    .option("multiLine", "false")
    .csv([str(file.resolve()) for file in csv_files])
)

print("Columns:", df.columns)
df.show(5, truncate=False)

required = [
    "ride_id", "started_at", "ended_at",
    "start_station_id", "end_station_id",
    "start_station_name", "end_station_name",
    "start_lat", "start_lng",
    "end_lat", "end_lng", "member_casual"
]

missing = set(required) - set(df.columns)
if missing:
    raise ValueError(f"Missing columns: {missing}")

# Select relevant columns
df = df.select(*required)

# Convert timestamps
df = (
    df.withColumn("started_at", to_timestamp("started_at"))
      .withColumn("ended_at", to_timestamp("ended_at"))
)

# Remove invalid records
df = df.dropna(subset=[
    "ride_id", "started_at", "ended_at",
    "start_station_id", "end_station_id"
])

# Remove duplicate trips
df = df.dropDuplicates(["ride_id"])

# Calculate duration in seconds
df = df.withColumn(
    "duration_seconds",
    unix_timestamp("ended_at") - unix_timestamp("started_at")
)

# Keep plausible trip durations
df = df.filter(
    (col("duration_seconds") > 0) &
    (col("duration_seconds") <= 86400)
)

# Validate coordinates
df = df.filter(
    col("start_lat").between(-90, 90) &
    col("start_lng").between(-180, 180) &
    col("end_lat").between(-90, 90) &
    col("end_lng").between(-180, 180)
)

print("Cleaned record count:", df.count())

# ---------------------------------
# 1. TRIPS AGGREGATION
# ---------------------------------
# Save cleaned trips
df.write.mode("overwrite").parquet(
    f"{OUTPUT_DIR}/trips"
)

# ---------------------------------
# 2. EVENT AGGREGATION
# ---------------------------------

# Create pickup events
pickups = df.select(
    col("ride_id"),
    lit("pickup").alias("event_type"),
    col("started_at").alias("event_time"),
    col("start_station_id").alias("station_id"),
    col("start_lat").alias("latitude"),
    col("start_lng").alias("longitude")
)

# Create return events
returns = df.select(
    col("ride_id"),
    lit("return").alias("event_type"),
    col("ended_at").alias("event_time"),
    col("end_station_id").alias("station_id"),
    col("end_lat").alias("latitude"),
    col("end_lng").alias("longitude")
)

events = pickups.unionByName(returns)

# Save events for Kafka replay
events.write.mode("overwrite").parquet(
    f"{OUTPUT_DIR}/events"
)

# ---------------------------------
# 3. HOURLY STATION AGGREGATION
# ---------------------------------
hourly_metrics = (
    events
    .groupBy(
        col("station_id"),
        window(col("event_time"), "1 hour")
    )
    .agg(
        sum(
            when(col("event_type") == "pickup", 1)
            .otherwise(0)
        ).alias("pickup_count"),

        sum(
            when(col("event_type") == "return", 1)
            .otherwise(0)
        ).alias("return_count")
    )
    .select(
        col("station_id"),
        col("window.start").alias("bucket_start"),
        col("pickup_count"),
        col("return_count")
    )
    .withColumn(
        "net_flow",
        col("return_count") - col("pickup_count")
    )
)

# Save hourly metrics
hourly_metrics.write.mode("overwrite").parquet(
    f"{OUTPUT_DIR}/hourly_metrics"
)

print("Hourly station metrics generated successfully.")

hourly_metrics.show(10, truncate=False)

print("Trip and event preparation completed.")

# ---------------------------------
# 4. STATION AGGREGATION
# ---------------------------------

# Extract stations from trip origins
start_stations = df.select(
    col("start_station_id").alias("station_id"),
    col("start_station_name").alias("station_name"),
    col("start_lat").alias("latitude"),
    col("start_lng").alias("longitude")
)

# Extract stations from trip destinations
end_stations = df.select(
    col("end_station_id").alias("station_id"),
    col("end_station_name").alias("station_name"),
    col("end_lat").alias("latitude"),
    col("end_lng").alias("longitude")
)

# Combine origin and destination stations
all_stations = (
    start_stations
    .unionByName(end_stations)
    .filter(col("station_id").isNotNull())
)

# Keep one record per station.
# first(..., ignorenulls=True) preserves available information.
stations = (
    all_stations
    .groupBy("station_id")
    .agg(
        first("station_name", ignorenulls=True).alias("station_name"),
        first("latitude", ignorenulls=True).alias("latitude"),
        first("longitude", ignorenulls=True).alias("longitude")
    )
)

# Save station information
stations.write.mode("overwrite").parquet(
    f"{OUTPUT_DIR}/stations"
)

print("Stations generated successfully.")
print("Unique station count:", stations.count())

stations.show(10, truncate=False)

# ---------------------------------
# 5. FINISH
# ---------------------------------

print("All preprocessing completed successfully.")

spark.stop()