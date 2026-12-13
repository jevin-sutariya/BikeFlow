#!/usr/bin/env bash

set -euo pipefail

PROJECT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

if [[ ! -f .env ]]; then
    echo "Missing .env. Copy .env.example to .env and set POSTGRES_PASSWORD." >&2
    exit 1
fi

if ! grep -Eq '^[[:space:]]*POSTGRES_PASSWORD[[:space:]]*=[[:space:]]*[^[:space:]#]' .env; then
    echo "Set a non-empty POSTGRES_PASSWORD in .env before starting BikeFlow." >&2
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

echo "Starting PostgreSQL..."
"${COMPOSE[@]}" up -d postgres

echo "Applying database migrations..."
"${COMPOSE[@]}" run --rm db-migrate

echo "Starting BikeFlow services..."
"${COMPOSE[@]}" --profile dashboard up --build -d

echo
echo "BikeFlow is starting:"
echo "  Dashboard: http://localhost:8501"
echo "  API:       http://localhost:8080"
echo
echo "Check service status with: ${COMPOSE[*]} ps"
echo "Follow coordinator logs with: ${COMPOSE[*]} logs -f agents-worker"
echo "Stop services with: ${COMPOSE[*]} --profile dashboard down"
echo "Ensure station-hour data is loaded in PostgreSQL before submitting a workflow."
