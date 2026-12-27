import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.engine import make_url

from twiggy.settings import settings


def _insert_legacy_rows(engine) -> tuple[int, int, int]:
    with engine.begin() as connection:
        user_id = connection.execute(
            text(
                """
                INSERT INTO users (email, password_hash, diet, allergens, city)
                VALUES ('migration-test@example.test', 'not-used', 'veg', '[]', 'Chennai')
                RETURNING id
                """
            )
        ).scalar_one()
        connection.execute(
            text(
                """
                INSERT INTO restaurants (
                    id, name, city, cuisine, description, lat, lng, rating,
                    open_hours, is_open, price_band
                )
                VALUES (
                    'RTST', 'Migration Kitchen', 'Chennai', 'Indian', 'fixture',
                    13, 80, 4.5, '10:00-23:00', true, 2
                )
                """
            )
        )
        connection.execute(
            text(
                """
                INSERT INTO dishes (
                    id, restaurant_id, name, veg_type, jain_friendly, spice_level,
                    allergens, price, prep_minutes, rating
                )
                VALUES (
                    'DTST', 'RTST', 'Fixture Dish', 'veg', true, 1,
                    '[]', 100, 10, 4.5
                )
                """
            )
        )
        cart_id = connection.execute(
            text(
                """
                INSERT INTO carts (user_id, items, restaurant_id, status)
                VALUES (:user_id, '[]', 'RTST', 'ordered')
                RETURNING id
                """
            ),
            {"user_id": user_id},
        ).scalar_one()
        order_id = connection.execute(
            text(
                """
                INSERT INTO orders (
                    user_id, restaurant_id, status, total, eta_minutes,
                    next_transition_at, delivery_address, details
                )
                VALUES (
                    :user_id, 'RTST', 'PLACED', 100, 10, NULL,
                    'Legacy address', '{}'
                )
                RETURNING id
                """
            ),
            {"user_id": user_id},
        ).scalar_one()
        connection.execute(
            text(
                """
                INSERT INTO order_items (
                    order_id, user_id, dish_id, dish_name, restaurant_id,
                    restaurant_name, quantity, unit_price, line_total
                )
                VALUES (
                    :order_id, :user_id, 'DTST', 'Fixture Dish', 'RTST',
                    'Migration Kitchen', 1, 100, 100
                )
                """
            ),
            {"order_id": order_id, "user_id": user_id},
        )
        legacy_confirmation_id = connection.execute(
            text(
                """
                INSERT INTO confirmations (user_id, order_id, confirmed)
                VALUES (:user_id, :order_id, true)
                RETURNING id
                """
            ),
            {"user_id": user_id, "order_id": order_id},
        ).scalar_one()
        connection.execute(
            text(
                """
                INSERT INTO checkout_confirmations (
                    user_id, cart_id, order_id, token_hash, snapshot_hash,
                    total, eta_minutes, eta_lat, eta_lng, expires_at,
                    used_at, created_at, budget_limit
                )
                VALUES (
                    :user_id, :cart_id, :order_id, :token_hash, :snapshot_hash,
                    100, 10, 13, 80, CURRENT_TIMESTAMP + INTERVAL '10 minutes',
                    CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, NULL
                )
                """
            ),
            {
                "user_id": user_id,
                "cart_id": cart_id,
                "order_id": order_id,
                "token_hash": "a" * 64,
                "snapshot_hash": "b" * 64,
            },
        )
    return user_id, order_id, legacy_confirmation_id


def _assert_confirmation_tables(engine, *, legacy_table: bool) -> None:
    tables = set(inspect(engine).get_table_names())
    assert ("confirmations" in tables) is legacy_table
    assert "checkout_confirmations" in tables


def test_confirmation_and_snapshot_migration_round_trip(monkeypatch) -> None:
    database_url = os.getenv("TWIGGY_MIGRATION_TEST_DATABASE_URL")
    if not database_url:
        pytest.skip("Set TWIGGY_MIGRATION_TEST_DATABASE_URL to an empty local PostgreSQL DB.")

    parsed_url = make_url(database_url)
    if parsed_url.get_backend_name() != "postgresql" or parsed_url.host not in {
        "localhost",
        "127.0.0.1",
        "::1",
    }:
        pytest.fail("Migration round-trip tests require an isolated local PostgreSQL database.")
    if not parsed_url.database or "test" not in parsed_url.database.casefold():
        pytest.fail("Migration test database name must contain 'test'.")

    engine = create_engine(database_url)
    if inspect(engine).get_table_names():
        engine.dispose()
        pytest.fail("Migration test database must be empty; refusing to alter existing tables.")

    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    monkeypatch.setattr(settings, "database_url", database_url)
    try:
        command.upgrade(config, "e1b8c4f2a901")
        _, order_id, legacy_id = _insert_legacy_rows(engine)

        command.upgrade(config, "head")
        _assert_confirmation_tables(engine, legacy_table=False)
        with engine.connect() as connection:
            migrated = connection.execute(
                text(
                    """
                    SELECT order_id, used_at, cart_id
                    FROM checkout_confirmations
                    WHERE legacy_confirmation_id = :legacy_id
                    """
                ),
                {"legacy_id": legacy_id},
            ).one()
            assert migrated.order_id == order_id
            assert migrated.used_at is not None
            assert migrated.cart_id is None
            indexes = inspect(connection).get_indexes("orders")
            assert any(
                index["name"] == "uq_orders_confirmation_id" and index["unique"]
                for index in indexes
            )
            order_columns = {
                column["name"] for column in inspect(connection).get_columns("orders")
            }
            assert "delivery_address_snapshot" in order_columns
            assert "restaurant_name_snapshot" in order_columns

        command.downgrade(config, "-1")
        _assert_confirmation_tables(engine, legacy_table=True)
        with engine.connect() as connection:
            restored = connection.execute(
                text(
                    """
                    SELECT id, user_id, order_id, confirmed
                    FROM confirmations
                    WHERE id = :legacy_id
                    """
                ),
                {"legacy_id": legacy_id},
            ).one()
            assert restored.id == legacy_id
            assert restored.order_id == order_id
            assert restored.confirmed is True
            checkout_columns = {
                column["name"]
                for column in inspect(connection).get_columns("checkout_confirmations")
            }
            assert "legacy_confirmation_id" not in checkout_columns
            assert "delivery_address_snapshot" not in {
                column["name"] for column in inspect(connection).get_columns("orders")
            }
            assert connection.execute(
                text("SELECT count(*) FROM checkout_confirmations")
            ).scalar_one() == 1

        command.upgrade(config, "head")
        _assert_confirmation_tables(engine, legacy_table=False)
        with engine.connect() as connection:
            assert connection.execute(
                text(
                    "SELECT count(*) FROM checkout_confirmations "
                    "WHERE legacy_confirmation_id = :legacy_id"
                ),
                {"legacy_id": legacy_id},
            ).scalar_one() == 1
    finally:
        engine.dispose()
