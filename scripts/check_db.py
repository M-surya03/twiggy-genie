"""Verify database connectivity, Alembic revision, table row counts, and seed invariants."""

from __future__ import annotations

import sys

from sqlalchemy import inspect, text

from twiggy.db import engine

EXPECTED_RESTAURANTS = 120
EXPECTED_DISHES = 3000
EXPECTED_CITIES = 6


def main() -> int:
    failed = False
    try:
        with engine.connect() as conn:
            version = conn.execute(text("SELECT version()")).scalar_one()
            print(f"Database server: {version}")

            inspector = inspect(conn)
            tables = sorted(inspector.get_table_names())

            if "alembic_version" in tables:
                revision = conn.execute(
                    text("SELECT version_num FROM alembic_version LIMIT 1")
                ).scalar_one_or_none()
                print(f"Alembic revision: {revision or '(none)'}")
                if not revision:
                    print("FAIL: alembic_version table is empty.", file=sys.stderr)
                    failed = True
            else:
                print("FAIL: alembic_version table is missing.", file=sys.stderr)
                failed = True

            print("\nTable row counts:")
            counts: dict[str, int] = {}
            for table in tables:
                count = int(conn.execute(text(f'SELECT COUNT(*) FROM "{table}"')).scalar_one())
                counts[table] = count
                print(f"  {table}: {count}")

            restaurant_count = counts.get("restaurants", -1)
            dish_count = counts.get("dishes", -1)
            if "cities" in tables:
                city_count = counts["cities"]
            elif "restaurants" in tables:
                city_count = int(
                    conn.execute(text("SELECT COUNT(DISTINCT city) FROM restaurants")).scalar_one()
                )
            else:
                city_count = -1

            print("\nSeed verification:")
            for label, actual, expected in (
                ("cities", city_count, EXPECTED_CITIES),
                ("restaurants", restaurant_count, EXPECTED_RESTAURANTS),
                ("dishes", dish_count, EXPECTED_DISHES),
            ):
                status = "OK" if actual == expected else "FAIL"
                print(f"  [{status}] {label}: {actual} (expected {expected})")
                if actual != expected:
                    failed = True
    except Exception as exc:
        print(f"FAIL: database check error: {exc}", file=sys.stderr)
        return 1

    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
