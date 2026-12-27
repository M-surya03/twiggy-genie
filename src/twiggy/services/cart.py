from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.guardrails import (
    DATASET_ALLERGENS,
    allergen_check,
    diet_check,
    restaurant_open_check,
)
from twiggy.models import Cart, CheckoutConfirmation, Dish, Restaurant, User
from twiggy.services.errors import ServiceError


def get_user_cart(db: Session, user_id: int, cart_id: int) -> Cart | None:
    return db.scalar(
        select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id)
    )


def _owned_cart(db: Session, user_id: int, *, lock: bool = False) -> Cart | None:
    statement = select(Cart).where(Cart.user_id == user_id, Cart.status == "open")
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def _invalidate_cart_previews(db: Session, cart_id: int) -> None:
    confirmations = db.scalars(
        select(CheckoutConfirmation)
        .where(
            CheckoutConfirmation.cart_id == cart_id,
            CheckoutConfirmation.used_at.is_(None),
        )
        .with_for_update()
    ).all()
    for confirmation in confirmations:
        confirmation.snapshot_hash = "0" * 64


def _dish_and_restaurant(
    db: Session,
    dish_id: str,
) -> tuple[Dish, Restaurant]:
    row = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(Dish.id == dish_id)
    ).first()
    if row is None:
        raise ServiceError("dish_not_found", "Dish not found.", 404)
    return row


def _enforce_dish_guardrails(
    dish: Dish,
    restaurant: Restaurant,
    profile: User,
    additional_allergens: list[str] | None = None,
) -> None:
    for violation in (
        restaurant_open_check(restaurant),
        diet_check(dish, profile),
        allergen_check(dish, profile, additional_allergens),
    ):
        if violation is not None:
            status_code = 409 if violation.code == "restaurant_closed" else 422
            raise ServiceError(violation.code, violation.message, status_code)


def _cart_data(db: Session, cart: Cart) -> dict[str, Any]:
    if not cart.items:
        return {
            "id": cart.id,
            "restaurant_id": cart.restaurant_id,
            "items": [],
            "total": 0,
        }
    dish_ids = [str(item.get("dish_id", "")) for item in cart.items]
    statement = select(Dish).where(Dish.id.in_(dish_ids))
    if cart.restaurant_id is not None:
        statement = statement.where(Dish.restaurant_id == cart.restaurant_id)
    dishes = {dish.id: dish for dish in db.scalars(statement).all()}
    if set(dish_ids) != dishes.keys():
        raise ServiceError("invalid_cart", "Cart contains an unavailable dish.", 409)

    items = []
    total = 0
    for item in cart.items:
        dish = dishes[str(item["dish_id"])]
        quantity = int(item.get("quantity", 1))
        line_total = dish.price * quantity
        total += line_total
        items.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "quantity": quantity,
                "unit_price": dish.price,
                "line_total": line_total,
                "allergens": dish.allergens,
                "additional_allergens": sorted(
                    item.get("additional_allergens", [])
                ),
            }
        )
    return {
        "id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": items,
        "total": total,
    }


def view_cart(db: Session, user_id: int) -> dict[str, Any]:
    cart = _owned_cart(db, user_id)
    if cart is None:
        return {"id": None, "restaurant_id": None, "items": [], "total": 0}
    return _cart_data(db, cart)


def view_cart_by_id(db: Session, user_id: int, cart_id: int) -> dict[str, Any]:
    cart = get_user_cart(db, user_id, cart_id)
    if cart is None:
        raise ServiceError("cart_not_found", "Cart not found.", 404)
    return {
        "id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": cart.items,
    }


def _apply_cart_additions(
    db: Session,
    user: User,
    additions: list[tuple[str, int, list[str]]],
    *,
    replace_dish_id: str | None = None,
    replace_cart: bool = False,
) -> dict[str, Any]:
    if not additions:
        raise ServiceError("empty_order_items", "Order has no items to add.", 409)

    validated_additions: list[tuple[Dish, Restaurant, int, list[str]]] = []
    for dish_id, quantity, raw_allergens in additions:
        if (
            isinstance(quantity, bool)
            or not isinstance(quantity, int)
            or quantity <= 0
        ):
            raise ServiceError("invalid_quantity", "Quantity must be positive.", 422)
        if not isinstance(raw_allergens, list) or any(
            not isinstance(value, str) for value in raw_allergens
        ):
            raise ServiceError(
                "invalid_cart",
                "Cart contains invalid allergen constraints.",
                409,
            )
        additional_allergens = sorted(set(raw_allergens))
        unsupported_allergens = sorted(set(additional_allergens) - DATASET_ALLERGENS)
        if unsupported_allergens:
            raise ServiceError(
                "unsupported_allergen",
                f"Unsupported allergens: {', '.join(unsupported_allergens)}.",
                422,
            )
        dish, restaurant = _dish_and_restaurant(db, dish_id)
        _enforce_dish_guardrails(dish, restaurant, user, additional_allergens)
        validated_additions.append(
            (dish, restaurant, quantity, additional_allergens)
        )

    restaurant_ids = {restaurant.id for _, restaurant, _, _ in validated_additions}
    if len(restaurant_ids) != 1:
        raise ServiceError(
            "one_restaurant_per_cart",
            "A cart can contain items from only one restaurant.",
            409,
        )
    restaurant = validated_additions[0][1]

    with db.begin_nested():
        cart = _owned_cart(db, user.id, lock=True)
        if cart is None:
            cart = Cart(
                user_id=user.id,
                restaurant_id=restaurant.id,
                status="open",
                items=[],
            )
            db.add(cart)
            db.flush()
        updated_items = [] if replace_cart else [dict(item) for item in cart.items]
        if replace_dish_id is not None:
            if not any(
                item.get("dish_id") == replace_dish_id for item in updated_items
            ):
                raise ServiceError("cart_item_not_found", "Cart item not found.", 404)
            updated_items = [
                item
                for item in updated_items
                if item.get("dish_id") != replace_dish_id
            ]
        if updated_items and cart.restaurant_id != restaurant.id:
            raise ServiceError(
                "one_restaurant_per_cart",
                "A cart can contain items from only one restaurant.",
                409,
            )
        for dish, _, quantity, additional_allergens in validated_additions:
            existing = next(
                (item for item in updated_items if item.get("dish_id") == dish.id),
                None,
            )
            if existing is None:
                updated_items.append(
                    {
                        "dish_id": dish.id,
                        "quantity": quantity,
                        "additional_allergens": additional_allergens,
                    }
                )
            else:
                existing["quantity"] = int(existing.get("quantity", 1)) + quantity
                existing["additional_allergens"] = sorted(
                    set(existing.get("additional_allergens", []))
                    | set(additional_allergens)
                )
        cart.restaurant_id = restaurant.id
        cart.items = updated_items
        _invalidate_cart_previews(db, cart.id)
        db.flush()
    db.commit()
    return view_cart(db, user.id)


def add_items_to_cart(
    db: Session,
    user: User,
    additions: list[tuple[str, int, list[str]]],
    *,
    replace_existing: bool = False,
) -> dict[str, Any]:
    return _apply_cart_additions(
        db,
        user,
        additions,
        replace_cart=replace_existing,
    )


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
    *,
    replace_dish_id: str | None = None,
    additional_allergens: list[str] | None = None,
) -> dict[str, Any]:
    return _apply_cart_additions(
        db,
        user,
        [(dish_id, quantity, additional_allergens or [])],
        replace_dish_id=replace_dish_id,
    )


def update_cart_item(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int,
) -> dict[str, Any]:
    if quantity <= 0:
        raise ServiceError("invalid_quantity", "Quantity must be positive.", 422)
    cart = _owned_cart(db, user.id)
    if cart is None or not any(item.get("dish_id") == dish_id for item in cart.items):
        raise ServiceError("cart_item_not_found", "Cart item not found.", 404)
    dish, restaurant = _dish_and_restaurant(db, dish_id)
    cart_item = next(item for item in cart.items if item.get("dish_id") == dish_id)
    additional_allergens = cart_item.get("additional_allergens", [])
    _enforce_dish_guardrails(dish, restaurant, user, additional_allergens)
    if cart.restaurant_id != restaurant.id:
        raise ServiceError("invalid_cart", "Cart restaurant does not match the dish.", 409)

    with db.begin_nested():
        cart = _owned_cart(db, user.id, lock=True)
        if cart is None:
            raise ServiceError("cart_not_found", "Cart not found.", 404)
        updated_items = [dict(item) for item in cart.items]
        existing = next(
            (item for item in updated_items if item.get("dish_id") == dish_id),
            None,
        )
        if existing is None:
            raise ServiceError("cart_item_not_found", "Cart item not found.", 404)
        existing["quantity"] = quantity
        cart.items = updated_items
        _invalidate_cart_previews(db, cart.id)
        db.flush()
    db.commit()
    return view_cart(db, user.id)


def remove_from_cart(db: Session, user_id: int, dish_id: str) -> dict[str, Any]:
    with db.begin_nested():
        cart = _owned_cart(db, user_id, lock=True)
        if cart is None:
            raise ServiceError("cart_not_found", "Cart not found.", 404)
        updated_items = [
            dict(item) for item in cart.items if item.get("dish_id") != dish_id
        ]
        if len(updated_items) == len(cart.items):
            raise ServiceError("cart_item_not_found", "Cart item not found.", 404)
        cart.items = updated_items
        if not updated_items:
            cart.restaurant_id = None
        _invalidate_cart_previews(db, cart.id)
        db.flush()
    db.commit()
    return view_cart(db, user_id)