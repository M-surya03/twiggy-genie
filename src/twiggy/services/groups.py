import secrets
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.guardrails import allergen_check, diet_check, restaurant_open_check
from twiggy.models import Dish, Group, GroupItem, Restaurant, User
from twiggy.services.cart import add_items_to_cart, view_cart
from twiggy.services.errors import ServiceError


def get_user_group(db: Session, user_id: int, group_id: int) -> Group | None:
    return db.scalar(
        select(Group).where(Group.id == group_id, Group.user_id == user_id)
    )


def _group_payload(db: Session, group: Group) -> dict[str, Any]:
    rows = db.execute(
        select(GroupItem, Dish, Restaurant)
        .join(Dish, Dish.id == GroupItem.dish_id)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(GroupItem.group_id == group.id)
        .order_by(GroupItem.id)
    ).all()
    items = []
    total = 0
    for item, dish, restaurant in rows:
        line_total = item.unit_price * item.quantity
        total += line_total
        items.append(
            {
                "id": item.id,
                "dish_id": dish.id,
                "dish_name": dish.name,
                "restaurant_id": restaurant.id,
                "restaurant_name": restaurant.name,
                "added_by": item.added_by,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
                "line_total": line_total,
            }
        )
    return {
        "id": group.id,
        "name": group.name,
        "share_code": group.share_code,
        "city": group.city,
        "status": group.status,
        "items": items,
        "total": total,
    }


def create_group_order(
    db: Session,
    user: User,
    name: str,
    city: str | None = None,
) -> dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise ServiceError("invalid_group_name", "Group name cannot be empty.", 422)
    group = Group(
        user_id=user.id,
        name=clean_name[:120],
        share_code=secrets.token_urlsafe(12),
        city=(city or user.city or "Bengaluru").strip()[:80],
        status="OPEN",
    )
    db.add(group)
    db.commit()
    db.refresh(group)
    return _group_payload(db, group)


def get_group_by_share_code(db: Session, share_code: str) -> dict[str, Any]:
    group = db.scalar(select(Group).where(Group.share_code == share_code))
    if group is None:
        raise ServiceError("group_not_found", "Shared group order not found.", 404)

    payload = _group_payload(db, group)
    city = group.city or "Bengaluru"
    menu_rows = db.execute(
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
        .where(
            Restaurant.is_open.is_(True),
            func.lower(Restaurant.city) == city.casefold(),
        )
        .order_by(Restaurant.rating.desc(), Dish.rating.desc())
        .limit(20)
    ).all()
    payload["available_dishes"] = [
        {
            "dish_id": dish.id,
            "name": dish.name,
            "restaurant_id": restaurant.id,
            "restaurant_name": restaurant.name,
            "price": dish.price,
            "veg_type": dish.veg_type,
        }
        for dish, restaurant in menu_rows
    ]
    return payload


def add_group_item_by_share_code(
    db: Session,
    share_code: str,
    user: User,
    *,
    dish_id: str,
    added_by: str,
    quantity: int = 1,
) -> dict[str, Any]:
    group = db.scalar(select(Group).where(Group.share_code == share_code))
    if group is None:
        raise ServiceError("group_not_found", "Shared group order not found.", 404)
    if group.status != "OPEN":
        raise ServiceError("group_closed", "This group order is no longer open.", 409)
    friend_name = added_by.strip()
    if not friend_name:
        raise ServiceError("invalid_name", "Please enter your name.", 422)
    if quantity <= 0:
        raise ServiceError("invalid_quantity", "Quantity must be at least 1.", 422)

    dish = db.get(Dish, dish_id)
    if dish is None:
        raise ServiceError("dish_not_found", "Dish not found.", 404)
    restaurant = db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise ServiceError("restaurant_not_found", "Restaurant not found.", 404)
    for violation in (
        restaurant_open_check(restaurant),
        diet_check(dish, user),
        allergen_check(dish, user),
    ):
        if violation is not None:
            status_code = 409 if violation.code == "restaurant_closed" else 422
            raise ServiceError(violation.code, violation.message, status_code)

    existing_items = db.scalars(
        select(GroupItem).where(GroupItem.group_id == group.id)
    ).all()
    if existing_items:
        existing_rest = db.get(Dish, existing_items[0].dish_id)
        if existing_rest is not None and existing_rest.restaurant_id != dish.restaurant_id:
            raise ServiceError(
                "single_restaurant_group",
                "Group items must come from the same restaurant.",
                409,
            )

    item = GroupItem(
        group_id=group.id,
        dish_id=dish.id,
        added_by_user_id=user.id,
        added_by=friend_name[:80],
        quantity=quantity,
        unit_price=dish.price,
    )
    db.add(item)
    db.commit()
    return get_group_by_share_code(db, share_code)


def sync_group_to_cart(db: Session, user: User, group_id: int) -> dict[str, Any]:
    group = get_user_group(db, user.id, group_id)
    if group is None:
        raise ServiceError("group_not_found", "Group not found.", 404)
    items = db.scalars(
        select(GroupItem).where(GroupItem.group_id == group.id).order_by(GroupItem.id)
    ).all()
    if not items:
        return view_cart(db, user.id)
    return add_items_to_cart(
        db,
        user,
        [(item.dish_id, item.quantity, []) for item in items],
        replace_existing=True,
    )
