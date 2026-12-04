import argparse
import csv
from datetime import date
from decimal import Decimal
from getpass import getpass
from pathlib import Path

import psycopg


def main():
    parser = argparse.ArgumentParser(
        description="Load monthly Pune temperatures into PostgreSQL."
    )
    parser.add_argument("csv_path", type=Path, help="Path to the temperature CSV")
    args = parser.parse_args()

    with args.csv_path.open(encoding="utf-8", newline="") as csv_file:
        rows = [
            (date.fromisoformat(row["month_start"]), Decimal(row["temperature_c"]))
            for row in csv.DictReader(csv_file)
        ]

    password = getpass("PostgreSQL password for postgres: ")

    with psycopg.connect(
        host="localhost",
        port=5433,
        dbname="pune_climate",
        user="postgres",
        password=password,
    ) as connection:
        with connection.cursor() as cursor:
            cursor.executemany(
                """
                INSERT INTO historical_monthly (month_start, temperature_c)
                VALUES (%s, %s)
                ON CONFLICT (month_start) DO UPDATE
                SET temperature_c = EXCLUDED.temperature_c
                """,
                rows,
            )

    print(f"Saved {len(rows)} rows from {args.csv_path}")


if __name__ == "__main__":
    main()