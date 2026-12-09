import os

import psycopg2


def main() -> None:
    connection = psycopg2.connect(
        host=os.environ["POSTGRES_HOST"],
        port=int(os.environ["POSTGRES_PORT"]),
        dbname=os.environ["POSTGRES_DB"],
        user=os.environ["POSTGRES_USER"],
        password=os.environ["POSTGRES_PASSWORD"],
    )

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_database(), current_user, version()")
            database, user, version = cursor.fetchone()
            print(f"Connected to database={database} as user={user}")
            print(f"Server: {version}")

            cursor.execute("SELECT COUNT(*) FROM public.stations")
            station_count = cursor.fetchone()[0]
            print(f"Read public.stations successfully; rows={station_count}")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
