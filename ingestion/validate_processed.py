import os
from pathlib import Path

os.environ["SPARK_LOCAL_IP"] = "127.0.0.1"

from pyspark.sql import SparkSession

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = PROJECT_ROOT / "data" / "processed"

spark = (
    SparkSession.builder
    .appName("BikeFlow Validation")
    .master("local[*]")
    .config("spark.driver.host", "127.0.0.1")
    .config("spark.driver.bindAddress", "0.0.0.0")
    .getOrCreate()
)

trips = spark.read.parquet(str(OUTPUT_DIR / "trips"))
events = spark.read.parquet(str(OUTPUT_DIR / "events"))

print("\n--- TRIPS ---")
trips.printSchema()
print("Trip count:", trips.count())
trips.show(5, truncate=False)

print("\n--- EVENTS ---")
events.printSchema()
print("Event count:", events.count())
events.show(5, truncate=False)

print("\n--- EVENT TYPES ---")
events.groupBy("event_type").count().show()

spark.stop()