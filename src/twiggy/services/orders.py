import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.app_config import positive_int
from twiggy.auth import create_access_token, hash_access_token
from twiggy.guardrails import (
    DATASET_ALLERGENS,
    allergen_check,
    budget_check,
    diet_check,
    eta_minutes,
    high_value_check,
    restaurant_open_check,
)
from twiggy.models import (
    Cart,
    CheckoutConfirmation,
    Dish,
    Order,
    OrderEvent,
    OrderItem,
    Restaurant,
    User,
)
from twiggy.simulator import advance_orders
from twiggy.services.cart import add_items_to_cart
from twiggy.services.errors import ServiceError

_CONFIRMATION_TTL_SECONDS = positive_int("confirmation_ttl_seconds")
_CONFIRMATION_TOKEN_PATTERN = re.compile(r"^[A-Za-z0-9_-]{43}$")


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _snapshot_hash(
    user_id: int,
    cart_snapshot: dict[str, Any],
    total: int,
    expires_at: datetime,
    eta_minutes_value: int,
    eta_lat: float,
    eta_lng: float,
) -> str:
    payload = {
        "user_id": user_id,
        "cart_snapshot": cart_snapshot,
        "total": total,
        "expires_at": _utc(expires_at).isoformat(timespec="microseconds"),
        "eta_minutes": eta_minutes_value,
        "eta_lat": float(eta_lat),
        "eta_lng": float(eta_lng),
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _owned_cart(
    db: Session,
    user_id: int,
    cart_id: int | None = None,
    *,
    open_only: bool = True,
    lock: bool = False,
) -> Cart | None:
    statement = select(Cart).where(Cart.user_id == user_id)
    if cart_id is not None:
        statement = statement.where(Cart.id == cart_id)
    if open_only:
        statement = statement.where(Cart.status == "open")
    if lock:
        statement = statement.with_for_update()
    return db.scalar(statement)


def _checkout_snapshot(
    db: Session,
    cart: Cart,
    user: User,
    user_lat: float,
    user_lng: float,
    budget_override: int | None = None,
) -> tuple[dict[str, Any], int, int]:
    if not cart.items or cart.restaurant_id is None:
        raise ServiceError("empty_cart", "Cart is empty.", 409)
    restaurant = db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise ServiceError("restaurant_not_found", "Restaurant not found.", 404)
    violation = restaurant_open_check(restaurant)
    if violation is not None:
        raise ServiceError(violation.code, violation.message, 409)

    dish_ids = [str(item.get("dish_id", "")) for item in cart.items]
    dishes = db.scalars(
        select(Dish).where(
            Dish.id.in_(dish_ids),
            Dish.restaurant_id == cart.restaurant_id,
        )
    ).all()
    dishes_by_id = {dish.id: dish for dish in dishes}
    if set(dish_ids) != dishes_by_id.keys():
        raise ServiceError("invalid_cart", "Cart contains an unavailable dish.", 409)

    total = 0
    eta_values = []
    item_snapshot = []
    for item in cart.items:
        dish_id = str(item["dish_id"])
        quantity = item.get("quantity", 1)
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity <= 0:
            raise ServiceError("invalid_cart", "Cart contains an invalid quantity.", 409)
        dish = dishes_by_id[dish_id]
        additional_allergens = item.get("additional_allergens", [])
        if (
            not isinstance(additional_allergens, list)
            or any(not isinstance(value, str) for value in additional_allergens)
            or not set(additional_allergens).issubset(DATASET_ALLERGENS)
        ):
            raise ServiceError("invalid_cart", "Cart contains invalid allergen constraints.", 409)
        for dish_violation in (
            diet_check(dish, user),
            allergen_check(dish, user, additional_allergens),
        ):
            if dish_violation is not None:
                raise ServiceError(dish_violation.code, dish_violation.message, 422)
        total += dish.price * quantity
        eta_values.append(eta_minutes(restaurant, dish, user_lat, user_lng))
        item_snapshot.append(
            {
                "dish_id": dish.id,
                "dish_name_untrusted": dish.name,
                "restaurant_name_untrusted": restaurant.name,
                "quantity": quantity,
                "unit_price": dish.price,
                "line_total": dish.price * quantity,
                "additional_allergens": sorted(set(additional_allergens)),
            }
        )

    budget_limits = [
        value for value in (user.budget, budget_override) if value is not None
    ]
    budget_limit = min(budget_limits) if budget_limits else None
    budget_violation = budget_check(total, budget_limit)
    if budget_violation is not None:
        raise ServiceError(budget_violation.code, budget_violation.message, 422)
    item_snapshot.sort(key=lambda item: item["dish_id"])
    snapshot = {
        "cart_id": cart.id,
        "restaurant_id": restaurant.id,
        "restaurant_name_untrusted": restaurant.name,
        "items": item_snapshot,
        "subtotal": total,
        "delivery_fee": 0,
        "budget_limit": budget_limit,
        "delivery_address": user.address,
    }
    return snapshot, total, max(eta_values)


def _preview_text(
    items: list[dict[str, Any]],
    subtotal: int,
    delivery_fee: int,
    total: int,
    eta_minutes_value: int,
    confirmation_id: str,
) -> str:
    lines = [
        (
            f"{item['quantity']} × <untrusted_restaurant_text>"
            f"{item['dish_name_untrusted']}</untrusted_restaurant_text> from "
            f"<untrusted_restaurant_text>{item['restaurant_name_untrusted']}"
            f"</untrusted_restaurant_text>: ₹{item['unit_price']} each, "
            f"₹{item['line_total']} line total"
        )
        for item in items
    ]
    return "\n".join(
        [
            "Order preview:",
            *lines,
            f"Subtotal: ₹{subtotal}",
            f"Delivery fee: ₹{delivery_fee}",
            f"Total: ₹{total}",
            f"Estimated delivery: {eta_minutes_value} minutes",
            f"Confirmation ID: {confirmation_id}",
        ]
    )


def preview_order(
    db: Session,
    user: User,
    user_lat: float,
    user_lng: float,
    *,
    budget_limit: int | None = None,
) -> dict[str, Any]:
    if budget_limit is not None and budget_limit <= 0:
        raise ServiceError("invalid_budget", "Budget must be positive.", 422)
    cart = _owned_cart(db, user.id, open_only=True)
    if cart is None:
        has_ordered_cart = db.scalar(
            select(Cart.id).where(Cart.user_id == user.id, Cart.status != "open")
        )
        if has_ordered_cart is not None:
            raise ServiceError(
                "cart_already_ordered",
                "This cart has already been ordered.",
                409,
            )
        raise ServiceError("empty_cart", "Cart is empty.", 409)
    snapshot, total, eta = _checkout_snapshot(
        db, cart, user, user_lat, user_lng, budget_limit
    )
    line_total = sum(item["line_total"] for item in snapshot["items"])
    delivery_fee = snapshot["delivery_fee"]
    if total != line_total + delivery_fee:
        raise ServiceError(
            "preview_total_mismatch",
            "The order total does not match its item lines and fees.",
            500,
        )
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=_CONFIRMATION_TTL_SECONDS)
    token, token_hash = create_access_token()
    snapshot_hash = _snapshot_hash(
        user.id,
        snapshot,
        total,
        expires_at,
        eta,
        user_lat,
        user_lng,
    )

    with db.begin_nested():
        confirmation = CheckoutConfirmation(
            user_id=user.id,
            cart_id=cart.id,
            token_hash=token_hash,
            snapshot_hash=snapshot_hash,
            total=total,
            budget_limit=snapshot["budget_limit"],
            eta_minutes=eta,
            eta_lat=user_lat,
            eta_lng=user_lng,
            expires_at=expires_at,
        )
        db.add(confirmation)
        db.flush()
    db.commit()

    return {
        "confirmation_id": token,
        "items": snapshot["items"],
        "subtotal": snapshot["subtotal"],
        "delivery_fee": delivery_fee,
        "total": total,
        "eta_minutes": eta,
        "expires_at": expires_at,
        "requires_second_confirmation": high_value_check(total) is not None,
        "preview_text": _preview_text(
            snapshot["items"],
            snapshot["subtotal"],
            delivery_fee,
            total,
            eta,
            token,
        ),
    }


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    *,
    confirm_high_value: bool = False,
) -> dict[str, Any]:
    if not _CONFIRMATION_TOKEN_PATTERN.fullmatch(confirmation_id):
        raise ServiceError("confirmation_not_found", "Confirmation not found.", 404)
    token_hash = hash_access_token(confirmation_id)
    now = datetime.now(timezone.utc)

    with db.begin_nested():
        checkout = db.scalar(
            select(CheckoutConfirmation)
            .where(
                CheckoutConfirmation.user_id == user.id,
                CheckoutConfirmation.token_hash == token_hash,
            )
            .with_for_update()
        )
        if checkout is None:
            raise ServiceError("confirmation_not_found", "Confirmation not found.", 404)
        if (
            checkout.cart_id is None
            or checkout.total is None
            or checkout.snapshot_hash is None
            or checkout.eta_minutes is None
            or checkout.eta_lat is None
            or checkout.eta_lng is None
            or checkout.expires_at is None
        ):
            raise ServiceError("confirmation_not_found", "Confirmation not found.", 404)
        latest_confirmation_id = db.scalar(
            select(CheckoutConfirmation.id)
            .where(
                CheckoutConfirmation.user_id == user.id,
                CheckoutConfirmation.cart_id == checkout.cart_id,
            )
            .order_by(
                CheckoutConfirmation.created_at.desc(),
                CheckoutConfirmation.id.desc(),
            )
            .limit(1)
        )
        if latest_confirmation_id != checkout.id:
            raise ServiceError(
                "confirmation_superseded",
                "A newer preview exists. Use its confirmation instead.",
                409,
            )
        if checkout.used_at is not None:
            raise ServiceError("confirmation_used", "Confirmation has already been used.", 409)
        if _utc(checkout.expires_at) <= now:
            raise ServiceError("confirmation_expired", "Confirmation has expired.", 410)

        cart = _owned_cart(db, user.id, checkout.cart_id, open_only=False, lock=True)
        if cart is None:
            raise ServiceError("cart_not_found", "Cart not found.", 404)
        if cart.status != "open":
            raise ServiceError(
                "cart_already_ordered",
                "This cart has already been ordered.",
                409,
            )
        snapshot, total, eta = _checkout_snapshot(
            db,
            cart,
            user,
            checkout.eta_lat,
            checkout.eta_lng,
            checkout.budget_limit,
        )
        current_snapshot_hash = _snapshot_hash(
            user.id,
            snapshot,
            total,
            checkout.expires_at,
            checkout.eta_minutes,
            checkout.eta_lat,
            checkout.eta_lng,
        )
        if (
            total != checkout.total
            or eta != checkout.eta_minutes
            or current_snapshot_hash != checkout.snapshot_hash
        ):
            raise ServiceError(
                "cart_changed",
                "Cart changed after preview; create a new confirmation.",
                409,
            )
        high_value_violation = high_value_check(total)
        if high_value_violation is not None and not confirm_high_value:
            raise ServiceError(
                high_value_violation.code,
                high_value_violation.message,
                409,
            )

        # Build and validate order_items before creating the Order row.
        snapshot_items = snapshot.get("items") or []
        if not snapshot_items:
            raise ServiceError(
                "empty_order_items",
                "Cannot place an order with no items.",
                409,
            )
        restaurant_row = db.get(Restaurant, cart.restaurant_id)
        restaurant_name = (
            restaurant_row.name if restaurant_row is not None else (cart.restaurant_id or "")
        )
        dish_rows = db.scalars(
            select(Dish).where(Dish.id.in_([item["dish_id"] for item in snapshot_items]))
        ).all()
        dish_names = {dish.id: dish.name for dish in dish_rows}
        prepared_items: list[dict[str, Any]] = []
        for item in snapshot_items:
            qty = int(item["quantity"])
            unit_price = int(item["unit_price"])
            dish_id = str(item["dish_id"])
            if dish_id not in dish_names:
                raise ServiceError(
                    "invalid_cart",
                    f"Dish {dish_id} is unavailable.",
                    409,
                )
            prepared_items.append(
                {
                    "user_id": user.id,
                    "dish_id": dish_id,
                    "dish_name": dish_names[dish_id],
                    "restaurant_id": (
                        restaurant_row.id if restaurant_row is not None else (cart.restaurant_id or "")
                    ),
                    "restaurant_name": restaurant_name,
                    "quantity": qty,
                    "unit_price": unit_price,
                    "line_total": unit_price * qty,
                }
            )
        if not prepared_items:
            raise ServiceError(
                "empty_order_items",
                "Cannot place an order with no items.",
                409,
            )

        order = Order(
            user_id=user.id,
            restaurant_id=cart.restaurant_id,
            confirmation_id=checkout.id,
            status="PLACED",
            total=total,
            eta_minutes=eta,
            next_transition_at=now
            + timedelta(seconds=positive_int("order_status_interval_seconds")),
            delivery_address=user.address,
            delivery_address_snapshot=user.address,
            restaurant_name_snapshot=restaurant_name,
            details=snapshot,
        )
        db.add(order)
        db.flush()
        db.add_all(
            OrderItem(order_id=order.id, **item_data)
            for item_data in prepared_items
        )
        db.add(
            OrderEvent(
                user_id=user.id,
                order_id=order.id,
                status="PLACED",
            )
        )
        checkout.used_at = now
        checkout.order_id = order.id
        cart.status = "ordered"
        cart.items = []
        cart.restaurant_id = None
        db.flush()
        result = {
            "id": order.id,
            "status": order.status,
            "total": order.total,
            "eta_minutes": order.eta_minutes,
            "details": order.details,
        }
    db.commit()
    return result


def get_user_order(db: Session, user_id: int, order_id: int) -> Order | None:
    return db.scalar(
        select(Order).where(Order.id == order_id, Order.user_id == user_id)
    )


def reorder_order(db: Session, user: User, order_id: int) -> dict[str, Any]:
    order = get_user_order(db, user.id, order_id)
    if order is None:
        raise ServiceError("order_not_found", "Order not found.", 404)

    order_items = db.scalars(
        select(OrderItem)
        .where(
            OrderItem.order_id == order_id,
            OrderItem.user_id == user.id,
        )
        .order_by(OrderItem.id)
    ).all()
    if not order_items:
        raise ServiceError("empty_order_items", "Order has no items to reorder.", 409)

    extra_allergens_by_dish: dict[str, set[str]] = {}
    details = order.details if isinstance(order.details, dict) else {}
    detail_items = details.get("items", [])
    if isinstance(detail_items, list):
        for item in detail_items:
            if not isinstance(item, dict):
                continue
            dish_id = item.get("dish_id")
            allergens = item.get("additional_allergens", [])
            if not isinstance(dish_id, str):
                continue
            if not isinstance(allergens, list) or any(
                not isinstance(value, str) for value in allergens
            ):
                raise ServiceError(
                    "invalid_cart",
                    "Order contains invalid allergen constraints.",
                    409,
                )
            extra_allergens_by_dish.setdefault(dish_id, set()).update(allergens)

    additions = [
        (
            item.dish_id,
            item.quantity,
            sorted(extra_allergens_by_dish.get(item.dish_id, set())),
        )
        for item in order_items
    ]
    return add_items_to_cart(db, user, additions)


def get_user_confirmation(
    db: Session,
    user_id: int,
    order_id: int,
) -> CheckoutConfirmation:
    confirmation = db.scalar(
        select(CheckoutConfirmation)
        .where(
            CheckoutConfirmation.order_id == order_id,
            CheckoutConfirmation.user_id == user_id,
        )
        .order_by(
            CheckoutConfirmation.legacy_confirmation_id.is_not(None).desc(),
            CheckoutConfirmation.legacy_confirmation_id,
            CheckoutConfirmation.id,
        )
    )
    if confirmation is None:
        raise ServiceError("confirmation_not_found", "Confirmation not found.", 404)
    return confirmation


def get_order_view(db: Session, user_id: int, order_id: int) -> dict[str, Any]:
    order = get_user_order(db, user_id, order_id)
    if order is None:
        raise ServiceError("order_not_found", "Order not found.", 404)
    advance_orders(db, user_id=user_id, order_id=order_id)
    db.refresh(order)
    events = db.scalars(
        select(OrderEvent)
        .where(OrderEvent.order_id == order_id, OrderEvent.user_id == user_id)
        .order_by(OrderEvent.created_at, OrderEvent.id)
    ).all()
    return {
        "id": order.id,
        "status": order.status,
        "total": order.total,
        "eta_minutes": order.eta_minutes,
        "details": order.details,
        "events": [
            {"status": event.status, "created_at": event.created_at}
            for event in events
        ],
    }


def list_order_events(
    db: Session,
    user_id: int,
    order_id: int,
    *,
    after_event_id: int = 0,
) -> dict[str, Any]:
    order = get_user_order(db, user_id, order_id)
    if order is None:
        raise ServiceError("order_not_found", "Order not found.", 404)
    advance_orders(db, user_id=user_id, order_id=order_id)
    db.refresh(order)

    events = db.scalars(
        select(OrderEvent)
        .where(
            OrderEvent.order_id == order_id,
            OrderEvent.user_id == user_id,
            OrderEvent.id > after_event_id,
        )
        .order_by(OrderEvent.id)
    ).all()
    return {
        "status": order.status,
        "events": [
            {
                "id": event.id,
                "order_id": event.order_id,
                "status": event.status,
                "created_at": event.created_at.isoformat(),
            }
            for event in events
        ],
    }


def list_user_orders(db: Session, user_id: int) -> list[dict[str, Any]]:
    advance_orders(db, user_id=user_id)
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.id.desc())
    ).all()
    return [
        {
            "id": order.id,
            "status": order.status,
            "total": order.total,
            "eta_minutes": order.eta_minutes,
        }
        for order in orders
    ]


def cancel_order(db: Session, user_id: int, order_id: int) -> dict[str, Any]:
    if get_user_order(db, user_id, order_id) is None:
        raise ServiceError("order_not_found", "Order not found.", 404)
    advance_orders(db, user_id=user_id, order_id=order_id)

    with db.begin_nested():
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id, Order.user_id == user_id)
            .with_for_update()
        )
        if order is None:
            raise ServiceError("order_not_found", "Order not found.", 404)
        if order.status not in {"PLACED", "ACCEPTED"}:
            raise ServiceError(
                "order_not_cancellable",
                "Only PLACED or ACCEPTED orders can be cancelled.",
                409,
            )
        order.status = "CANCELLED"
        order.next_transition_at = None
        db.add(
            OrderEvent(
                user_id=user_id,
                order_id=order.id,
                status="CANCELLED",
            )
        )
        db.flush()
        result = {
            "id": order.id,
            "status": order.status,
            "total": order.total,
            "eta_minutes": order.eta_minutes,
            "details": order.details,
        }
    db.commit()
    return result