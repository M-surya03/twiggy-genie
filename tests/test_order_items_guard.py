from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.auth import create_access_token, hash_password
from twiggy.models import (
    AccessToken,
    CheckoutConfirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Restaurant,
    User,
)
from twiggy.services.cart import add_to_cart
from twiggy.services.errors import ServiceError
from twiggy.services.orders import place_order, preview_order


def _seed_user_and_two_dishes(db_session: Session) -> tuple[User, str, Dish, Dish]:
    user = User(
        email=f"items-guard-{uuid4().hex}@example.test",
        password_hash=hash_password("correct-horse-battery"),
        diet="nonveg",
        allergens=[],
        budget=None,
        city="Chennai",
        address="12 Test Street, Chennai",
    )
    db_session.add(user)
    db_session.flush()
    token, token_hash = create_access_token()
    db_session.add(AccessToken(user_id=user.id, token_hash=token_hash))

    restaurant = Restaurant(
        id="R990",
        name="Atomic Kitchen",
        city="Chennai",
        cuisine="North Indian",
        description="Test restaurant",
        lat=13.08,
        lng=80.27,
        rating=4.6,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish_a = Dish(
        id="D9901",
        restaurant_id="R990",
        name="Butter Chicken",
        veg_type="nonveg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=300,
        prep_minutes=15,
        rating=4.5,
    )
    dish_b = Dish(
        id="D9902",
        restaurant_id="R990",
        name="Garlic Naan",
        veg_type="veg",
        jain_friendly=False,
        spice_level=1,
        allergens=[],
        price=80,
        prep_minutes=10,
        rating=4.4,
    )
    db_session.add_all([restaurant, dish_a, dish_b])
    db_session.commit()
    return user, token, dish_a, dish_b


def test_place_order_with_two_items_persists_all_rows_atomically(
    db_session: Session,
) -> None:
    user, _, dish_a, dish_b = _seed_user_and_two_dishes(db_session)
    add_to_cart(db_session, user, dish_a.id, 1)
    add_to_cart(db_session, user, dish_b.id, 2)

    preview = preview_order(db_session, user, 13.08, 80.27)
    placed = place_order(db_session, user, preview["confirmation_id"])

    order = db_session.get(Order, placed["id"])
    assert order is not None

    items = db_session.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id)
    ).all()
    assert len(items) == 2
    assert sum(item.line_total for item in items) == order.total
    assert order.total == 300 + (80 * 2)

    events = db_session.scalars(
        select(OrderEvent).where(OrderEvent.order_id == order.id)
    ).all()
    assert len(events) == 1
    assert events[0].status == "PLACED"

    confirmation = db_session.scalar(
        select(CheckoutConfirmation).where(CheckoutConfirmation.order_id == order.id)
    )
    assert confirmation is not None
    assert confirmation.used_at is not None


def test_place_order_rolls_back_when_item_dish_is_missing(
    db_session: Session,
) -> None:
    user, _, dish_a, dish_b = _seed_user_and_two_dishes(db_session)
    add_to_cart(db_session, user, dish_a.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)

    # Remove the dish after preview so item validation/insert fails
    db_session.delete(dish_a)
    db_session.commit()

    orders_before = db_session.scalar(select(func.count(Order.id))) or 0
    with pytest.raises(ServiceError):
        place_order(db_session, user, preview["confirmation_id"])

    orders_after = db_session.scalar(select(func.count(Order.id))) or 0
    assert orders_after == orders_before


def test_every_order_in_db_has_at_least_one_item(db_session: Session) -> None:
    user, _, dish_a, dish_b = _seed_user_and_two_dishes(db_session)
    add_to_cart(db_session, user, dish_a.id, 1)
    add_to_cart(db_session, user, dish_b.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)
    place_order(db_session, user, preview["confirmation_id"])

    orphan_ids = db_session.scalars(
        select(Order.id)
        .outerjoin(OrderItem, OrderItem.order_id == Order.id)
        .where(OrderItem.id.is_(None))
    ).all()
    assert orphan_ids == []
