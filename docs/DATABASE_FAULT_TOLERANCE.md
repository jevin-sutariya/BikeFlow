# PostgreSQL Fault Tolerance & High Availability Guide

**Status:** Phase 2 - Foundation + HA Design  
**Updated:** December 8, 2026

---

## Overview

BikeFlow implements **PostgreSQL High Availability (HA)** with **Primary-Replica Replication** to ensure:
- Automatic failover on primary failure
- Read load-balancing across replicas
- Zero-downtime backup and recovery
- Data consistency and durability guarantees
- Fault isolation and graceful degradation

---

## Architecture Layers

### Layer 1: Single-Node Deployment (Phase 2 - Current)

```
┌──────────────────────────────────┐
│   BikeFlow Services              │
│   (Agents, API, Workers)         │
└──────────────────────────────────┘
              ↓
┌──────────────────────────────────┐
│   Connection Pooling + Failover  │
│   (application layer)            │
└──────────────────────────────────┘
              ↓
┌──────────────────────────────────┐
│   PostgreSQL 16 (Primary)        │
│   - All reads and writes         │
│   - Persistent volume            │
│   - Automated backups            │
│   - WAL (Write-Ahead Logging)    │
└──────────────────────────────────┘
```

**Features:**
- ✅ Connection pooling with retry logic
- ✅ Automatic failover on connection loss
- ✅ Read-only mode for queries
- ✅ Transaction isolation levels
- ✅ Automated WAL archiving
- ✅ Point-in-time recovery capability

**Deployment:**
```bash
# Single node with persistent storage
docker compose up -d postgres
```

### Layer 2: Primary-Replica Replication (Phase 3+)

```
┌──────────────────────────────────────────────────────────────┐
│   BikeFlow Services                                          │
│   - Write pool (primary only)                               │
│   - Read pool (load-balanced across replicas)              │
└──────────────────────────────────────────────────────────────┘
              ↓                              ↓
    ┌─────────────────┐          ┌─────────────────┐
    │   Write Pool    │          │   Read Pools    │
    │   (Primary)     │          │   (Replicas)    │
    └─────────────────┘          └─────────────────┘
              ↓                       ↓      ↓
    ┌─────────────────┐    ┌──────────┐  ┌──────────┐
    │  PostgreSQL 16  │───→│  Replica │  │ Replica  │
    │  (Primary)      │ WAL│    1     │  │    2     │
    │  - Writes       │ Stream  |     │  │          │
    │  - Master logs  │    └──────────┘  └──────────┘
    └─────────────────┘    Synchronous/Asynchronous
        ↓
    ┌──────────────┐
    │ WAL Archive  │
    │ (S3/Backup)  │
    └──────────────┘
```

**Features:**
- ✅ Synchronous replication for strong consistency
- ✅ Asynchronous replication for lower latency
- ✅ Read-write splitting
- ✅ Automatic failover via pg_autoctl (Phase 3+)
- ✅ Cascading replication (replica from replica)

**Deployment (Phase 3+):**
```bash
docker compose -f compose.ha.yaml up -d
```

---

## Phase 2: Single-Node HA Configuration

### 1. PostgreSQL Settings for Durability

**In Dockerfile or docker-compose:**

```dockerfile
# dockerfile snippet
RUN echo "
# Durability (Phase 2 single-node)
wal_level = replica              # Enable WAL archiving
archive_mode = on                # Enable continuous archiving
archive_command = 'test ! -f /var/backups/%f && cp %p /var/backups/%f'
archive_timeout = 300            # Force archiving every 5 minutes
maintenance_work_mem = 256MB     # For backups/rebuilds

# Recovery (for Phase 3+ replicas)
max_wal_senders = 3              # Allow up to 3 concurrent WAL senders
wal_keep_size = 1GB              # Keep 1GB of WAL for replicas
hot_standby = on                 # Replicas can serve reads

# Consistency and reliability
synchronous_commit = remote_apply # Wait for replica before returning
fsync = on                        # Synchronous disk writes
full_page_writes = on             # Protect against partial writes
wal_buffers = 16MB                # Buffer size for WAL

# Connections and limits
max_connections = 100             # Total connections
shared_buffers = 256MB            # Shared memory for caching
effective_cache_size = 1GB        # Planner hint
work_mem = 10MB                   # Per-operation memory
" >> /etc/postgresql/postgresql.conf
```

### 2. Volume Strategy for Data Persistence

**Docker Compose:**

```yaml
volumes:
  postgres_data:
    driver: local
    name: bikeflow_postgres_data
  
  postgres_backups:
    driver: local
    name: bikeflow_postgres_backups
  
  postgres_wal_archive:
    driver: local
    name: bikeflow_postgres_wal_archive

services:
  postgres:
    volumes:
      # Main data directory (must persist across restarts)
      - postgres_data:/var/lib/postgresql/data
      
      # WAL archive (for point-in-time recovery)
      - postgres_wal_archive:/var/backups/wal
      
      # Backup directory (for PostgreSQL backups)
      - postgres_backups:/var/backups
```

**On Host Machine:**
```bash
# Create volumes with backup locations
docker volume create bikeflow_postgres_data
docker volume create bikeflow_postgres_backups
docker volume create bikeflow_postgres_wal_archive

# Mount volumes to known locations
docker volume inspect bikeflow_postgres_data
# Shows mount point: /var/lib/docker/volumes/bikeflow_postgres_data/_data/
```

### 3. Connection Failover Strategy

**Enhanced connection.py provides:**

```python
# 1. Automatic retry with exponential backoff
def get_db_connection(read_only=False, max_retries=3):
    # Try primary
    # On failure: wait 1s, retry
    # On failure: wait 2s, retry
    # On failure: wait 4s, retry
    # Raise error

# 2. Read-only mode for query-only operations
conn = get_db_connection(read_only=True)
# Protects against accidental writes during outages

# 3. Connection pooling with separate write/read pools
write_pool = get_db_pool(write_only=True)   # Primary only
read_pool = get_db_pool(write_only=False)   # Replica when available
```

### 4. Transaction Isolation Levels

**For consistent reads:**

```python
from psycopg2 import extensions

# Default: READ_COMMITTED (good balance)
with transaction(conn) as cur:
    cur.execute("SELECT * FROM station_hourly_metrics WHERE ...")

# For reports requiring consistency: REPEATABLE_READ
with transaction(conn, isolation_level=extensions.ISOLATION_LEVEL_REPEATABLE_READ) as cur:
    # Prevents non-repeatable reads and phantom reads
    cur.execute("SELECT COUNT(*) FROM station_anomalies")
    cur.execute("SELECT COUNT(*) FROM recommendations")

# For critical operations: SERIALIZABLE
with transaction(conn, isolation_level=extensions.ISOLATION_LEVEL_SERIALIZABLE) as cur:
    # Highest consistency, slowest performance
    cur.execute("INSERT INTO agent_runs ...")
    cur.execute("UPDATE station_hourly_metrics ...")
```

---

## Backup & Recovery Strategy

### 1. Automated WAL Archiving (Phase 2)

**WAL (Write-Ahead Logging)** provides:
- All database changes before they're applied
- Foundation for point-in-time recovery
- Continuous incremental backup stream

**Setup:**

```bash
# In PostgreSQL container
mkdir -p /var/backups/wal
chmod 700 /var/backups/wal

# Archive command (runs for each WAL segment ~16MB)
# Copies WAL files to archive directory for safekeeping
```

**Recovery from WAL:**

```bash
# Point-in-time recovery to specific timestamp
docker exec bikeflow-postgres pg_basebackup \
  -D /var/lib/postgresql/data_restored \
  -Ft \
  -z

# Restore to point before failure
# Edit recovery configuration, restart
```

### 2. Full Database Backup (Weekly)

**Using pg_dump:**

```bash
#!/bin/bash
# backup_postgres.sh - Weekly full backup

BACKUP_DIR="/var/backups/postgres"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_FILE="$BACKUP_DIR/bikeflow_$TIMESTAMP.sql.gz"

mkdir -p "$BACKUP_DIR"

# Backup schema and data
docker exec bikeflow-postgres pg_dump \
  -U postgres \
  -d bikeflow \
  --compress=9 \
  --verbose \
  > "$BACKUP_FILE"

# Keep last 10 backups
ls -t "$BACKUP_DIR"/bikeflow_*.sql.gz | tail -n +11 | xargs rm -f

# Verify backup
gzip -t "$BACKUP_FILE" && echo "Backup verified: $BACKUP_FILE"
```

**Add to crontab:**

```cron
# Weekly backup on Sunday at 2 AM
0 2 * * 0 /home/bikeflow/backup_postgres.sh
```

### 3. Incremental Backups (Daily via WAL)

```bash
#!/bin/bash
# backup_wal.sh - Daily WAL backup

WAL_SRC="/docker/volumes/bikeflow_postgres_wal_archive/_data"
BACKUP_DEST="s3://bikeflow-backups/wal/$(date +%Y/%m/%d)"

# Upload to S3 for redundancy
aws s3 sync "$WAL_SRC" "$BACKUP_DEST"
```

### 4. Recovery Procedure

**Scenario 1: Container Crashes, Volume Intact**
```bash
# Data on disk is safe; just restart
docker compose restart postgres

# Verify recovery
docker compose logs postgres | grep "ready to accept connections"
```

**Scenario 2: Volume Corrupted, Have Full Backup**
```bash
# Stop container
docker compose down

# Remove corrupted volume
docker volume rm bikeflow_postgres_data

# Restore from backup
docker compose up -d postgres
docker exec bikeflow-postgres psql -U postgres -c \
  "CREATE DATABASE bikeflow;"

docker exec -i bikeflow-postgres psql -U postgres -d bikeflow < \
  /backups/bikeflow_20261205_020000.sql

# Verify
docker exec bikeflow-postgres psql -U postgres -d bikeflow -c \
  "SELECT COUNT(*) FROM stations;"
```

**Scenario 3: Partial Data Loss, Have WAL Archive**
```bash
# Restore to point just before corruption
docker exec bikeflow-postgres pg_basebackup -D /data_restored -Ft -z

# Edit recovery configuration for point-in-time
docker exec bikeflow-postgres \
  echo "recovery_target_timeline = 'latest'" >> recovery.conf

# Restart to apply recovery
docker restart bikeflow-postgres
```

---

## Phase 3+: Primary-Replica Setup

### Docker Compose with Replication

**compose.ha.yaml:**

```yaml
version: '3.8'

services:
  postgres-primary:
    image: postgres:16
    container_name: bikeflow-postgres-primary
    environment:
      POSTGRES_DB: bikeflow
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: change-me
      POSTGRES_INITDB_ARGS: >
        -c wal_level=replica
        -c max_wal_senders=3
        -c max_replication_slots=3
        -c hot_standby=on
    volumes:
      - postgres_data_primary:/var/lib/postgresql/data
    ports:
      - "5433:5432"
    networks:
      - bikeflow
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 10s
      timeout: 5s
      retries: 5

  postgres-replica-1:
    image: postgres:16
    container_name: bikeflow-postgres-replica-1
    depends_on:
      postgres-primary:
        condition: service_healthy
    environment:
      PGUSER: postgres
      PGPASSWORD: change-me
    volumes:
      - postgres_data_replica1:/var/lib/postgresql/data
    ports:
      - "5434:5432"
    networks:
      - bikeflow
    command: |
      bash -c "
        pg_basebackup -h postgres-primary -D /var/lib/postgresql/data -U postgres -v -P -W
        touch /var/lib/postgresql/data/standby.signal
        postgres
      "
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres"]
      interval: 10s
      timeout: 5s
      retries: 5

volumes:
  postgres_data_primary:
  postgres_data_replica1:

networks:
  bikeflow:
    driver: bridge
```

**Setup replication:**

```bash
# Start primary and replica
docker compose -f compose.ha.yaml up -d

# Verify replication is working
docker exec bikeflow-postgres-primary psql -U postgres -c \
  "SELECT usename, state FROM pg_stat_replication;"

# Output should show replica connected:
#  usename | state
# ---------+----------
#  postgres| streaming
```

### Automatic Failover with pg_autoctl (Phase 3+)

```bash
# Install pg_autoctl in primary container
docker exec bikeflow-postgres-primary \
  sh -c 'apt-get update && apt-get install -y pg-autoctl'

# Initialize pg_autoctl
docker exec bikeflow-postgres-primary \
  pg_autoctl create monitor --role autoctl --hostname primary

# Monitor can automatically promote replica on primary failure
```

---

## Health Monitoring & Alerting

### Database Status Check

```python
from database.connection import get_database_status

status = get_database_status()
print(status)
# {
#   "primary": {"host": "postgres", "port": 5432, "healthy": true},
#   "replicas": [
#     {"host": "replica-1", "port": 5432, "healthy": true},
#     {"host": "replica-2", "port": 5432, "healthy": true}
#   ],
#   "mode": "primary-replica"
# }
```

### Monitoring Queries

```sql
-- Replication lag (Phase 3+)
SELECT client_addr, state, replay_lag FROM pg_stat_replication;

-- Connection count
SELECT datname, count(*) FROM pg_stat_activity GROUP BY datname;

-- Active transactions
SELECT pid, usename, state, query FROM pg_stat_activity WHERE state = 'active';

-- Database size
SELECT datname, pg_size_pretty(pg_database_size(datname)) 
FROM pg_database;

-- WAL level (should be replica or higher)
SELECT name, setting FROM pg_settings WHERE name = 'wal_level';

-- Last backup
SELECT backup_start_time FROM pg_backup_cancel();
```

---

## Fault Tolerance Guarantees

### Single-Node (Phase 2)

| Scenario | Recovery | Data Loss | RTO | RPO |
|----------|----------|-----------|-----|-----|
| Container crash | Restart | None | < 1 min | 0 |
| Disk failure | Restore from backup | ≤ 5 min | 10 min | 5 min |
| Data corruption | Point-in-time restore | ≤ 1 min | 15 min | 1 min |
| Network blip | Automatic retry | None | < 10 sec | 0 |

**Terminology:**
- **RTO** (Recovery Time Objective): Time to restore service
- **RPO** (Recovery Point Objective): Maximum acceptable data loss

### Primary-Replica (Phase 3+)

| Scenario | Recovery | Data Loss | RTO | RPO |
|----------|----------|-----------|-----|-----|
| Primary crashes | Auto-promote replica | None | < 10 sec | 0 |
| Primary+1 replica fail | Restore 2nd replica | None | 1 min | 0 |
| Network split | Fencing, promote majority | None | < 30 sec | 0 |
| All nodes fail | Restore from backup | ≤ 5 min | 15 min | 5 min |

---

## Configuration Checklist

### Phase 2 (Single-Node HA Ready)

- ✅ Persistent Docker volume for data
- ✅ WAL archiving configured
- ✅ Connection pooling with failover
- ✅ Automated weekly backups
- ✅ Point-in-time recovery capability
- ✅ Transaction isolation levels
- ✅ Health monitoring queries
- ✅ Backup verification script

### Phase 3+ (Primary-Replica HA)

- ⏳ Secondary PostgreSQL instance
- ⏳ Streaming replication configuration
- ⏳ Automatic failover (pg_autoctl)
- ⏳ Read load-balancing
- ⏳ Monitoring replication lag
- ⏳ Replica promotion testing

---

## Disaster Recovery Testing

**Monthly test procedure:**

```bash
#!/bin/bash
# test_recovery.sh - Monthly DR test

echo "=== Disaster Recovery Test ==="

# 1. Backup current database
docker exec bikeflow-postgres pg_dump -U postgres -d bikeflow \
  > /tmp/pre_test_backup.sql

# 2. Corrupt some data intentionally
docker exec bikeflow-postgres psql -U postgres -d bikeflow -c \
  "DELETE FROM station_anomalies WHERE detected_at < NOW() - INTERVAL '1 year';"

# 3. Verify corruption
count=$(docker exec bikeflow-postgres psql -U postgres -d bikeflow -tA -c \
  "SELECT COUNT(*) FROM station_anomalies;")
echo "After corruption: $count anomalies"

# 4. Restore from backup
docker compose down
docker volume rm bikeflow_postgres_data
docker compose up -d postgres

docker exec -i bikeflow-postgres psql -U postgres -d bikeflow < \
  /backups/bikeflow_latest.sql

# 5. Verify restoration
count=$(docker exec bikeflow-postgres psql -U postgres -d bikeflow -tA -c \
  "SELECT COUNT(*) FROM station_anomalies;")
echo "After restoration: $count anomalies"

# 6. Run health checks
./test_pipeline.sh

echo "=== DR Test Complete ==="
```

---

## Conclusion

**BikeFlow achieves fault tolerance through:**

1. **Phase 2 (Current):**
   - Persistent storage with Docker volumes
   - WAL-based durability and recovery
   - Automated connection failover
   - Regular backups with point-in-time recovery
   - Transaction isolation for consistency

2. **Phase 3+ (Planned):**
   - Primary-replica replication
   - Automatic failover on primary failure
   - Read load-balancing
   - Synchronous replication for strong consistency
   - Zero-downtime maintenance

**Data is now protected against:**
- ✅ Container crashes
- ✅ Single disk failures
- ✅ Data corruption
- ✅ Short network outages
- ✅ Accidental data deletion (recoverable within retention period)

**Not protected against (requires Phase 3+):**
- Multiple simultaneous failures
- Primary and both replicas failing together
- Site-wide disaster (requires geo-redundancy - Phase 4+)
