#!/usr/bin/env bash

set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if [[ ! -f .env ]]; then
    echo "Missing .env. Copy .env.example to .env and set POSTGRES_PASSWORD." >&2
    exit 1
fi

if ! grep -Eq '^[[:space:]]*POSTGRES_PASSWORD[[:space:]]*=[[:space:]]*[^[:space:]#]' .env; then
    echo "Set a non-empty POSTGRES_PASSWORD in .env before loading data." >&2
    exit 1
fi

if ! command -v docker >/dev/null 2>&1; then
    echo "Docker is not installed or is not available on PATH." >&2
    exit 1
fi

if docker compose version >/dev/null 2>&1; then
    COMPOSE=(docker compose)
elif command -v docker-compose >/dev/null 2>&1; then
    COMPOSE=(docker-compose)
else
    echo "Docker Compose is not installed or is not available on PATH." >&2
    exit 1
fi

if ! docker info >/dev/null 2>&1; then
    echo "Docker is not running. Start Docker Desktop, then run this script again." >&2
    exit 1
fi

docker volume create bikeflow_postgres_data >/dev/null
docker volume create bikeflow_kafka_data >/dev/null

shopt -s nullglob
raw_zips=(data/raw/*.zip)
extracted_csvs=(data/extracted/*.csv)

has_processed_data=false
if [[ -f data/processed/stations/_SUCCESS ]] \
    && [[ -f data/processed/hourly_metrics/_SUCCESS ]] \
    && find data/processed/stations -maxdepth 1 -type f -name '*.parquet' -print -quit | grep -q . \
    && find data/processed/hourly_metrics -maxdepth 1 -type f -name '*.parquet' -print -quit | grep -q .; then
    has_processed_data=true
fi

if [[ "$has_processed_data" != true ]]; then
    if ((${#raw_zips[@]} == 0 && ${#extracted_csvs[@]} == 0)); then
        echo "No processed Parquet data or raw CSV/ZIP input was found." >&2
        echo "Place the trip-data ZIP in data/raw or CSV files in data/extracted." >&2
        exit 1
    fi

    echo "Preparing station and hourly data from raw files..."
    "${COMPOSE[@]}" --profile preprocess run --build --rm spark-preprocess
fi

echo "Applying database migrations..."
"${COMPOSE[@]}" run --rm db-migrate

echo "Loading processed data into PostgreSQL..."
"${COMPOSE[@]}" --profile tools run --build --rm data-loader

echo "Data loading completed."
