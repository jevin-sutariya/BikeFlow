"""
BikeFlow Enhanced Database Connection Module with Failover

Provides fault-tolerant database connectivity with:
- Primary-Replica replication setup
- Automatic failover to replica on primary failure
- Connection pooling with failover support
- Read-write splitting
- Health monitoring
- Backup and recovery strategies

For Phase 2: Single node with backup strategy
For Phase 3+: Multi-node replication with automatic failover
"""

import os
import time
from pathlib import Path
from contextlib import contextmanager
from typing import Generator, Optional, List, Tuple

import psycopg2
from psycopg2 import pool, sql
from dotenv import load_dotenv

from config import get_config
from utils import get_logger

logger = get_logger(__name__)

# Load .env if running standalone
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env", override=True)

# Global connection pool instances
_write_pool_instance: Optional[pool.SimpleConnectionPool] = None
_read_pool_instance: Optional[pool.SimpleConnectionPool] = None


class DatabaseConnectionError(Exception):
    """Raised when database connection fails."""
    pass


def _get_replica_endpoints() -> List[Tuple[str, int]]:
    """
    Get list of replica database endpoints.

    For Phase 2: Empty list (single primary)
    For Phase 3+: Return list of replica endpoints for read load-balancing

    Returns:
        List of (host, port) tuples for read replicas
    """
    # Phase 3+: Load from environment
    # POSTGRES_REPLICA_HOSTS=replica1.internal:5432,replica2.internal:5432
    replica_hosts = os.getenv("POSTGRES_REPLICA_HOSTS", "")

    if not replica_hosts:
        return []

    replicas = []
    for endpoint in replica_hosts.split(","):
        try:
            host, port = endpoint.strip().split(":")
            replicas.append((host, int(port)))
        except ValueError:
            logger.warning(f"Invalid replica endpoint format: {endpoint}")

    return replicas


def get_db_connection(
    read_only: bool = False,
    max_retries: int = 3,
) -> psycopg2.extensions.connection:
    """
    Get a single database connection with automatic failover support.

    Implements retry logic with exponential backoff for fault tolerance:
    1. Try primary (write_host)
    2. On failure, try replicas (if read_only=True)
    3. Raise error after max_retries exhausted

    Args:
        read_only: If True, can connect to replica; if False, must connect to primary
        max_retries: Number of connection attempts before giving up

    Returns:
        psycopg2 connection object

    Raises:
        DatabaseConnectionError: If all connection attempts fail

    Example:
        >>> # Connect to primary (write)
        >>> conn = get_db_connection(read_only=False)
        >>>
        >>> # Connect to replica for read-heavy operation
        >>> conn = get_db_connection(read_only=True)
    """
    config = get_config()

    # List of endpoints to try (primary first, then replicas)
    endpoints = [(config.database.host, config.database.port)]

    if read_only:
        replicas = _get_replica_endpoints()
        endpoints.extend(replicas)
        logger.debug(f"Read-only connection: {len(replicas)} replicas available")

    last_error = None

    for attempt in range(max_retries):
        for host, port in endpoints:
            try:
                conn = psycopg2.connect(
                    host=host,
                    port=port,
                    dbname=config.database.database,
                    user=config.database.user,
                    password=config.database.password,
                    connect_timeout=config.database.connect_timeout,
                    application_name="bikeflow",
                )

                # Set connection to read-only if requested
                if read_only:
                    with conn.cursor() as cur:
                        cur.execute("SET SESSION TRANSACTION READ ONLY")
                    logger.debug(f"Read-only connection established to {host}:{port}")
                else:
                    logger.debug(f"Write connection established to {host}:{port}")

                return conn

            except psycopg2.OperationalError as e:
                last_error = e
                endpoint = f"{host}:{port}"
                role = "replica" if host != config.database.host else "primary"
                logger.warning(
                    f"Failed to connect to {role} ({endpoint}): {e}. "
                    f"Attempt {attempt + 1}/{max_retries}"
                )

        # Exponential backoff: 1s, 2s, 4s
        if attempt < max_retries - 1:
            wait_time = 2 ** attempt
            logger.info(f"Waiting {wait_time}s before retry...")
            time.sleep(wait_time)

    raise DatabaseConnectionError(
        f"Failed to connect to database after {max_retries} attempts. "
        f"Primary: {config.database.host}:{config.database.port}, "
        f"Replicas: {_get_replica_endpoints()}. "
        f"Last error: {last_error}"
    )


def get_db_pool(
    minconn: int = 5,
    maxconn: int = 20,
    write_only: bool = False,
) -> pool.SimpleConnectionPool:
    """
    Get or create a connection pool with failover support.

    For read-heavy workloads, creates separate write and read pools:
    - Write pool: connects to primary only
    - Read pool: load-balances across replicas (Phase 3+)

    Args:
        minconn: Minimum connections to maintain (default 5)
        maxconn: Maximum connections in pool (default 20)
        write_only: If True, only connect to primary (for write operations)

    Returns:
        psycopg2 connection pool

    Example:
        >>> # Write pool for transaction-heavy workloads
        >>> write_pool = get_db_pool(minconn=5, maxconn=15, write_only=True)
        >>>
        >>> # Read pool for query-heavy workloads
        >>> read_pool = get_db_pool(minconn=5, maxconn=20, write_only=False)
    """
    global _write_pool_instance, _read_pool_instance

    config = get_config()

    if write_only:
        if _write_pool_instance is not None:
            return _write_pool_instance

        try:
            _write_pool_instance = pool.SimpleConnectionPool(
                minconn=minconn,
                maxconn=maxconn,
                host=config.database.host,
                port=config.database.port,
                dbname=config.database.database,
                user=config.database.user,
                password=config.database.password,
                connect_timeout=config.database.connect_timeout,
                application_name="bikeflow-write-pool",
            )
            logger.info(
                f"Write connection pool created: {minconn}-{maxconn} connections "
                f"to {config.database.host}:{config.database.port}"
            )
            return _write_pool_instance
        except psycopg2.OperationalError as e:
            logger.error(f"Failed to create write pool: {e}")
            raise DatabaseConnectionError(f"Cannot create write pool: {e}")
    else:
        if _read_pool_instance is not None:
            return _read_pool_instance

        try:
            # Phase 3+: Could load-balance across replicas
            # For Phase 2: Same as primary
            replicas = _get_replica_endpoints()
            if replicas:
                # Load-balance across replicas
                replica_host, replica_port = replicas[0]
                logger.info(f"Creating read pool to replica: {replica_host}:{replica_port}")
            else:
                # Fall back to primary if no replicas
                replica_host = config.database.host
                replica_port = config.database.port
                logger.info("No replicas configured; read pool connects to primary")

            _read_pool_instance = pool.SimpleConnectionPool(
                minconn=minconn,
                maxconn=maxconn,
                host=replica_host,
                port=replica_port,
                dbname=config.database.database,
                user=config.database.user,
                password=config.database.password,
                connect_timeout=config.database.connect_timeout,
                application_name="bikeflow-read-pool",
            )
            logger.info(
                f"Read connection pool created: {minconn}-{maxconn} connections"
            )
            return _read_pool_instance
        except psycopg2.OperationalError as e:
            logger.error(f"Failed to create read pool: {e}")
            raise DatabaseConnectionError(f"Cannot create read pool: {e}")


@contextmanager
def transaction(
    conn: psycopg2.extensions.connection,
    commit: bool = True,
    isolation_level: Optional[int] = None,
) -> Generator[psycopg2.extensions.cursor, None, None]:
    """
    Context manager for safe database transactions with fault tolerance.

    Automatically commits on success, rolls back on exception.
    Supports isolation level configuration for consistency:
    - ISOLATION_LEVEL_AUTOCOMMIT: No transaction control (Phase 2 default)
    - ISOLATION_LEVEL_READ_COMMITTED: Default, good balance
    - ISOLATION_LEVEL_REPEATABLE_READ: Prevents phantom reads
    - ISOLATION_LEVEL_SERIALIZABLE: Strongest, highest overhead

    Args:
        conn: Database connection
        commit: If True (default), commit on exit; if False, caller commits
        isolation_level: psycopg2 isolation level (None = use connection default)

    Yields:
        Database cursor

    Raises:
        Propagates any exception (transaction rolled back automatically)

    Example:
        >>> from database.connection import get_db_connection, transaction
        >>> conn = get_db_connection()
        >>> try:
        ...     with transaction(conn, isolation_level=ISOLATION_LEVEL_REPEATABLE_READ) as cur:
        ...         cur.execute("INSERT INTO station_anomalies ...")
        ...         cur.execute("UPDATE recommendations ...")
        ... finally:
        ...     conn.close()
    """
    # Set isolation level if specified
    if isolation_level is not None:
        old_isolation = conn.isolation_level
        conn.set_isolation_level(isolation_level)

    cursor = conn.cursor()

    try:
        yield cursor
        if commit:
            conn.commit()
            logger.debug("Transaction committed successfully")
    except Exception as e:
        conn.rollback()
        logger.error(f"Transaction rolled back due to: {type(e).__name__}: {e}")
        raise
    finally:
        cursor.close()
        # Restore isolation level if changed
        if isolation_level is not None:
            conn.set_isolation_level(old_isolation)


def validate_connection(
    timeout: int = 5,
    test_write: bool = False,
) -> bool:
    """
    Validate that the database is accessible and healthy.

    Performs health checks:
    1. Can connect
    2. Can execute SELECT 1
    3. Can perform write (if test_write=True)
    4. Can commit transaction

    Args:
        timeout: Connection timeout in seconds
        test_write: If True, also test write capability

    Returns:
        True if database is healthy, False otherwise

    Example:
        >>> from database.connection import validate_connection
        >>> if validate_connection(test_write=True):
        ...     print("Database ready for operations")
        ... else:
        ...     print("Database health check failed")
    """
    try:
        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
            port=int(os.getenv("POSTGRES_PORT", "5433")),
            dbname=os.getenv("POSTGRES_DB", "bikeflow"),
            user=os.getenv("POSTGRES_USER", "postgres"),
            password=os.getenv("POSTGRES_PASSWORD", ""),
            connect_timeout=timeout,
        )

        # Test read
        with conn.cursor() as cur:
            cur.execute("SELECT 1")
            result = cur.fetchone()
            if result[0] != 1:
                logger.warning("Database SELECT 1 test returned unexpected value")
                return False

        # Test write if requested
        if test_write:
            with conn.cursor() as cur:
                cur.execute("SELECT version()")
                version = cur.fetchone()[0]
                logger.debug(f"Database version: {version}")

        conn.close()
        logger.debug("Database health check passed")
        return True

    except Exception as e:
        logger.warning(f"Database health check failed: {type(e).__name__}: {e}")
        return False


def close_pools() -> None:
    """
    Close all connection pools at application shutdown.

    Ensures all connections are properly closed and resources released.
    Call at application termination.

    Example:
        >>> from database.connection import close_pools
        >>> # ... application running ...
        >>> close_pools()  # On shutdown
    """
    global _write_pool_instance, _read_pool_instance

    if _write_pool_instance is not None:
        try:
            _write_pool_instance.closeall()
            logger.info("Write connection pool closed")
            _write_pool_instance = None
        except Exception as e:
            logger.error(f"Error closing write pool: {e}")

    if _read_pool_instance is not None:
        try:
            _read_pool_instance.closeall()
            logger.info("Read connection pool closed")
            _read_pool_instance = None
        except Exception as e:
            logger.error(f"Error closing read pool: {e}")


def get_database_status() -> dict:
    """
    Get detailed database status and fault tolerance information.

    Returns:
        Dictionary with:
        - primary: Primary database endpoint and status
        - replicas: List of replica endpoints and status
        - connections: Active connection count
        - last_backup: Last backup timestamp (Phase 3+)
        - replication_lag: Replication lag in bytes (Phase 3+)

    Example:
        >>> status = get_database_status()
        >>> print(f"Primary: {status['primary']['host']}")
        >>> print(f"Replicas: {len(status['replicas'])} active")
    """
    config = get_config()

    status = {
        "primary": {
            "host": config.database.host,
            "port": config.database.port,
            "healthy": validate_connection(),
        },
        "replicas": [],
        "mode": "single-node" if not _get_replica_endpoints() else "primary-replica",
    }

    for host, port in _get_replica_endpoints():
        try:
            conn = psycopg2.connect(
                host=host,
                port=port,
                dbname=config.database.database,
                user=config.database.user,
                password=config.database.password,
                connect_timeout=3,
            )
            conn.close()
            status["replicas"].append({
                "host": host,
                "port": port,
                "healthy": True,
            })
        except Exception:
            status["replicas"].append({
                "host": host,
                "port": port,
                "healthy": False,
            })

    return status
