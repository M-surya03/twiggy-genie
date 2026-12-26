from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.auth import create_access_token, hash_password
from twiggy.models import (
    AccessToken,
    Cart,
    Dish,
    Order,
    OrderItem,
    Restaurant,
    User,
)
from twiggy.services.cart import add_to_cart
from twiggy.services.errors import ServiceError
from twiggy.services.orders import place_order, preview_order


def _setup(db_session: Session) -> tuple[User, Dish, Dish]:
    user = User(
        email=f"dup-guard-{uuid4().hex}@example.test",
        password_hash=hash_password("correct-horse-battery"),
        diet="nonveg",
        allergens=[],
        budget=None,
        city="Chennai",
        address="42 Main Road, Chennai",
    )
    db_session.add(user)
    db_session.flush()
    _, token_hash = create_access_token()
    db_session.add(AccessToken(user_id=user.id, token_hash=token_hash))

    restaurant = Restaurant(
        id="R995",
        name="Single Cart Kitchen",
        city="Chennai",
        cuisine="South Indian",
        description="Test kitchen",
        lat=13.08,
        lng=80.27,
        rating=4.5,
        open_hours="10:00-23:00",
        is_open=True,
        price_band=2,
    )
    dish_1 = Dish(
        id="D9951",
        restaurant_id="R995",
        name="Masala Dosa",
        veg_type="veg",
        jain_friendly=False,
        spice_level=2,
        allergens=[],
        price=140,
        prep_minutes=12,
        rating=4.5,
    )
    dish_2 = Dish(
        id="D9952",
        restaurant_id="R995",
        name="Filter Coffee",
        veg_type="veg",
        jain_friendly=True,
        spice_level=1,
        allergens=[],
        price=60,
        prep_minutes=5,
        rating=4.7,
    )
    db_session.add_all([restaurant, dish_1, dish_2])
    db_session.commit()
    return user, dish_1, dish_2


def test_reusing_same_confirmation_id_fails_and_creates_only_one_order(
    db_session: Session,
) -> None:
    user, dish_1, _ = _setup(db_session)
    cart_data = add_to_cart(db_session, user, dish_1.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)
    first = place_order(db_session, user, preview["confirmation_id"])
    assert first["status"] == "PLACED"

    with pytest.raises(ServiceError) as exc_info:
        place_order(db_session, user, preview["confirmation_id"])
    assert exc_info.value.code == "confirmation_used"

    order_count = db_session.scalar(
        select(func.count(Order.id)).where(Order.user_id == user.id)
    )
    assert order_count == 1
    cart = db_session.get(Cart, cart_data["id"])
    assert cart is not None
    assert cart.status == "ordered"


def test_preview_after_place_without_adding_item_returns_cart_already_ordered(
    db_session: Session,
) -> None:
    user, dish_1, _ = _setup(db_session)
    add_to_cart(db_session, user, dish_1.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)
    place_order(db_session, user, preview["confirmation_id"])

    with pytest.raises(ServiceError) as exc_info:
        preview_order(db_session, user, 13.08, 80.27)
    assert exc_info.value.code == "cart_already_ordered"


def test_adding_item_after_order_creates_new_cart_and_keeps_old_ordered(
    db_session: Session,
) -> None:
    user, dish_1, dish_2 = _setup(db_session)
    first_cart = add_to_cart(db_session, user, dish_1.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)
    place_order(db_session, user, preview["confirmation_id"])

    second_cart = add_to_cart(db_session, user, dish_2.id, 2)
    assert second_cart["id"] != first_cart["id"]

    old_cart = db_session.get(Cart, first_cart["id"])
    new_cart = db_session.get(Cart, second_cart["id"])
    assert old_cart is not None and old_cart.status == "ordered"
    assert new_cart is not None and new_cart.status == "open"


def test_cart_changed_after_preview_is_rejected(
    db_session: Session,
) -> None:
    user, dish_1, dish_2 = _setup(db_session)
    add_to_cart(db_session, user, dish_1.id, 1)
    preview = preview_order(db_session, user, 13.08, 80.27)

    add_to_cart(db_session, user, dish_2.id, 1)
    with pytest.raises(ServiceError) as exc_info:
        place_order(db_session, user, preview["confirmation_id"])
    assert exc_info.value.code == "cart_changed"


def test_order_total_equals_sum_of_order_items_line_totals(
    db_session: Session,
) -> None:
    user, dish_1, dish_2 = _setup(db_session)
    add_to_cart(db_session, user, dish_1.id, 2)
    add_to_cart(db_session, user, dish_2.id, 3)
    preview = preview_order(db_session, user, 13.08, 80.27)
    placed = place_order(db_session, user, preview["confirmation_id"])

    items = db_session.scalars(
        select(OrderItem).where(OrderItem.order_id == placed["id"])
    ).all()
    assert len(items) == 2
    assert sum(item.line_total for item in items) == placed["total"]
    assert placed["total"] == (140 * 2) + (60 * 3)
