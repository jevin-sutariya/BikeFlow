"""
Seed BikeFlow demo data into PostgreSQL.

Creates:
- Demo users (admin, manager, driver, public)
- Demo trucks
- Demo drivers
- Demo routes with stops

Usage:
    python -m database.seed_demo_data
"""

import os
from pathlib import Path
from dotenv import load_dotenv

from database.connection import get_db_connection, DatabaseConnectionError
from utils.password_utils import hash_password
from utils import get_logger

logger = get_logger(__name__)

# Load environment
ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env", override=True)


def seed_demo_data():
    """Seed demo data into the database."""
    try:
        conn = get_db_connection(read_only=False)
        cursor = conn.cursor()

        logger.info("🌱 Seeding demo data...")

        # ====================================================================
        # 1. Demo Users
        # ====================================================================
        demo_users = [
            {
                "username": "admin",
                "email": "admin@bikeflow.local",
                "password": "admin123",
                "full_name": "Administrator",
                "role": "admin",
            },
            {
                "username": "manager",
                "email": "manager@bikeflow.local",
                "password": "manager123",
                "full_name": "Operations Manager",
                "role": "manager",
            },
            {
                "username": "driver1",
                "email": "driver1@bikeflow.local",
                "password": "driver123",
                "full_name": "John Smith",
                "role": "driver",
            },
            {
                "username": "driver2",
                "email": "driver2@bikeflow.local",
                "password": "driver123",
                "full_name": "Jane Doe",
                "role": "driver",
            },
        ]

        for user in demo_users:
            # Get role_id
            cursor.execute("SELECT role_id FROM roles WHERE role_name = %s", (user["role"],))
            role_result = cursor.fetchone()
            if not role_result:
                logger.warning(f"Role '{user['role']}' not found. Skipping user '{user['username']}'")
                continue

            role_id = role_result[0]
            password_hash = hash_password(user["password"])

            # Insert user (or ignore if exists)
            cursor.execute(
                """
                INSERT INTO users (username, email, password_hash, full_name, role_id, is_active)
                VALUES (%s, %s, %s, %s, %s, true)
                ON CONFLICT (username) DO NOTHING
                """,
                (user["username"], user["email"], password_hash, user["full_name"], role_id),
            )
            logger.info(f"✓ Created/verified user: {user['username']} ({user['role']})")

        conn.commit()

        # ====================================================================
        # 2. Demo Trucks
        # ====================================================================
        demo_trucks = [
            {"truck_id": "TRUCK-001", "truck_name": "Rebalancer Alpha", "capacity": 100},
            {"truck_id": "TRUCK-002", "truck_name": "Rebalancer Beta", "capacity": 100},
            {"truck_id": "TRUCK-003", "truck_name": "Rebalancer Gamma", "capacity": 100},
        ]

        for truck in demo_trucks:
            cursor.execute(
                """
                INSERT INTO trucks (truck_id, truck_name, capacity, is_active)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (truck_id) DO NOTHING
                """,
                (truck["truck_id"], truck["truck_name"], truck["capacity"]),
            )
            logger.info(f"✓ Created/verified truck: {truck['truck_id']}")

        conn.commit()

        # ====================================================================
        # 3. Demo Drivers (Link to trucks)
        # ====================================================================
        cursor.execute("SELECT user_id FROM users WHERE username = %s", ("driver1",))
        driver1_result = cursor.fetchone()

        cursor.execute("SELECT user_id FROM users WHERE username = %s", ("driver2",))
        driver2_result = cursor.fetchone()

        if driver1_result:
            cursor.execute(
                """
                INSERT INTO drivers (user_id, truck_id, phone_number, is_available)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (user_id) DO NOTHING
                """,
                (driver1_result[0], "TRUCK-001", "+1-555-0101"),
            )
            logger.info("✓ Created/verified driver: driver1 (assigned to TRUCK-001)")

        if driver2_result:
            cursor.execute(
                """
                INSERT INTO drivers (user_id, truck_id, phone_number, is_available)
                VALUES (%s, %s, %s, true)
                ON CONFLICT (user_id) DO NOTHING
                """,
                (driver2_result[0], "TRUCK-002", "+1-555-0102"),
            )
            logger.info("✓ Created/verified driver: driver2 (assigned to TRUCK-002)")

        conn.commit()

        # ====================================================================
        # 4. Demo Data Summary
        # ====================================================================
        cursor.execute("SELECT COUNT(*) FROM users")
        user_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM trucks")
        truck_count = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM drivers")
        driver_count = cursor.fetchone()[0]

        logger.info("=" * 60)
        logger.info("✅ Demo data seeded successfully!")
        logger.info(f"   Users: {user_count}")
        logger.info(f"   Trucks: {truck_count}")
        logger.info(f"   Drivers: {driver_count}")
        logger.info("=" * 60)
        logger.info("Demo Credentials:")
        logger.info("  - Admin:   username=admin, password=admin123")
        logger.info("  - Manager: username=manager, password=manager123")
        logger.info("  - Driver1: username=driver1, password=driver123")
        logger.info("  - Driver2: username=driver2, password=driver123")
        logger.info("=" * 60)

        cursor.close()
        conn.close()

    except DatabaseConnectionError as e:
        logger.error(f"❌ Database connection failed: {e}")
        raise
    except Exception as e:
        logger.error(f"❌ Failed to seed demo data: {e}")
        raise


if __name__ == "__main__":
    seed_demo_data()
