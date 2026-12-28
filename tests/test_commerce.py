import json
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session, sessionmaker

import twiggy.routes.order_routes as order_routes
import twiggy.services.orders as order_service
import twiggy.simulator as simulator
from twiggy.models import (
    Cart,
    CheckoutConfirmation,
    Dish,
    DishAllergen,
    Order,
    OrderEvent,
    Restaurant,
    User,
)
from twiggy.services.errors import ServiceError
from twiggy.simulator import advance_orders


def create_user(client, email: str = "buyer@example.test") -> str:
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert signup.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def add_restaurant(
    db: Session,
    restaurant_id: str,
    *,
    is_open: bool = True,
    city: str = "Bengaluru",
    cuisine: str = "South Indian",
    rating: float = 4.5,
    lat: float = 13.0,
    lng: float = 77.0,
) -> Restaurant:
    restaurant = Restaurant(
        id=restaurant_id,
        name=f"Restaurant {restaurant_id}",
        city=city,
        cuisine=cuisine,
        description="Local restaurant",
        lat=lat,
        lng=lng,
        rating=rating,
        open_hours="10:00-23:00",
        is_open=is_open,
        price_band=2,
    )
    db.add(restaurant)
    return restaurant


def add_dish(
    db: Session,
    dish_id: str,
    restaurant_id: str,
    *,
    veg_type: str = "veg",
    jain_friendly: bool = True,
    allergens: list[str] | None = None,
    price: int = 300,
    prep_minutes: int = 10,
    rating: float = 4.2,
) -> Dish:
    dish_allergens = allergens or []
    dish = Dish(
        id=dish_id,
        restaurant_id=restaurant_id,
        name=f"Dish {dish_id}",
        veg_type=veg_type,
        jain_friendly=jain_friendly,
        spice_level=2,
        allergens=dish_allergens,
        price=price,
        prep_minutes=prep_minutes,
        rating=rating,
    )
    db.add(dish)
    db.flush()
    db.add_all(
        DishAllergen(dish_id=dish_id, allergen=allergen)
        for allergen in dish_allergens
    )
    return dish


def test_search_filters_in_sql_and_menu_reports_exclusions(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"allergens": ["peanut"]},
    )
    add_restaurant(db_session, "R901")
    add_restaurant(db_session, "R902", is_open=False)
    add_dish(db_session, "D9001", "R901", price=300, prep_minutes=10)
    add_dish(db_session, "D9002", "R901", veg_type="egg")
    add_dish(db_session, "D9003", "R901", allergens=["peanut"])
    add_dish(db_session, "D9004", "R902")
    db_session.commit()

    results = client.get(
        "/catalog/search",
        params={
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "veg": True,
            "min_price": 100,
            "max_price": 400,
            "min_rating": 4,
            "max_eta_minutes": 10,
            "user_lat": 13,
            "user_lng": 77,
        },
        headers=auth(token),
    )
    assert results.status_code == 200
    assert [row["dish"]["id"] for row in results.json()] == ["D9001"]

    menu = client.get("/catalog/restaurants/R901/menu", headers=auth(token))
    assert menu.status_code == 200
    dishes = {row["dish"]["id"]: row for row in menu.json()["dishes"]}
    assert dishes["D9001"]["can_order"] is True
    assert dishes["D9002"]["reasons"][0]["code"] == "diet_conflict"
    assert dishes["D9003"]["reasons"][0]["code"] == "allergen_conflict"

    closed_menu = client.get("/catalog/restaurants/R902/menu", headers=auth(token))
    assert all(
        "restaurant_closed" in [reason["code"] for reason in row["reasons"]]
        for row in closed_menu.json()["dishes"]
    )


def test_cart_rejects_closed_restaurants_and_allergen_dishes(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"allergens": ["peanut"]},
    )
    add_restaurant(db_session, "R901", is_open=False)
    add_restaurant(db_session, "R902")
    add_dish(db_session, "D9001", "R901")
    add_dish(db_session, "D9002", "R902", allergens=["peanut"])
    db_session.commit()

    closed = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001", "quantity": 1},
    )
    allergen = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9002", "quantity": 1},
    )

    assert closed.status_code == 409
    assert closed.json()["code"] == "restaurant_closed"
    assert allergen.status_code == 422
    assert allergen.json()["code"] == "allergen_conflict"
    assert client.get("/cart", headers=auth(token)).json()["items"] == []


def test_cart_accepts_items_from_only_one_restaurant(client, db_session: Session) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_restaurant(db_session, "R902")
    add_dish(db_session, "D9001", "R901")
    add_dish(db_session, "D9002", "R902")
    db_session.commit()

    first = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001"},
    )
    second = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9002"},
    )

    assert first.status_code == 201
    assert second.status_code == 409
    assert second.json()["code"] == "one_restaurant_per_cart"


def test_reorder_copies_order_items_into_a_new_cart(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()
    added = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001", "quantity": 2},
    )
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    old_cart_id = added.json()["id"]

    reordered = client.post(
        f"/orders/{placed.json()['id']}/reorder",
        headers=auth(token),
    )

    assert reordered.status_code == 201
    data = reordered.json()
    assert data["id"] != old_cart_id
    assert data["restaurant_id"] == "R901"
    assert data["items"][0]["dish_id"] == "D9001"
    assert data["items"][0]["quantity"] == 2
    assert data["total"] == 600
    assert db_session.get(Cart, old_cart_id).status == "ordered"


def test_reorder_does_not_expose_another_users_order(
    client,
    db_session: Session,
) -> None:
    owner_token = create_user(client, "reorder-owner@example.test")
    other_token = create_user(client, "reorder-other@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(owner_token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(owner_token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(owner_token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )

    reordered = client.post(
        f"/orders/{placed.json()['id']}/reorder",
        headers=auth(other_token),
    )

    assert reordered.status_code == 404
    assert reordered.json()["code"] == "order_not_found"
    assert client.get("/cart", headers=auth(other_token)).json()["items"] == []


def test_reorder_rechecks_diet_before_creating_a_cart(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    profile = client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"diet": "nonveg"},
    )
    assert profile.status_code == 200
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", veg_type="veg")
    add_dish(db_session, "D9002", "R901", veg_type="nonveg", jain_friendly=False)
    db_session.commit()
    for dish_id in ("D9001", "D9002"):
        assert client.post(
            "/cart/items",
            headers=auth(token),
            json={"dish_id": dish_id},
        ).status_code == 201
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    assert placed.status_code == 201
    profile = client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"diet": "veg"},
    )
    assert profile.status_code == 200

    reordered = client.post(
        f"/orders/{placed.json()['id']}/reorder",
        headers=auth(token),
    )

    assert reordered.status_code == 422
    assert reordered.json()["code"] == "diet_conflict"
    assert client.get("/cart", headers=auth(token)).json()["items"] == []


def test_reorder_preserves_additional_allergen_constraints(
    client,
    db_session: Session,
) -> None:
    token = create_user(client, "reorder-allergen@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    added = client.post(
        "/cart/items",
        headers=auth(token),
        json={
            "dish_id": "D9001",
            "additional_allergens": ["peanut"],
        },
    )
    assert added.status_code == 201
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    assert placed.status_code == 201

    dish = db_session.get(Dish, "D9001")
    assert dish is not None
    dish.allergens = ["peanut"]
    db_session.commit()
    reordered = client.post(
        f"/orders/{placed.json()['id']}/reorder",
        headers=auth(token),
    )

    assert reordered.status_code == 422
    assert reordered.json()["code"] == "allergen_conflict"
    assert client.get("/cart", headers=auth(token)).json()["items"] == []


def test_place_order_is_atomic_and_confirmation_cannot_be_reused(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    address = "42 Example Road, Bengaluru"
    profile = client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"address": address},
    )
    assert profile.status_code == 200
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})

    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]
    stored_confirmation = db_session.scalar(select(CheckoutConfirmation))
    assert stored_confirmation is not None
    assert stored_confirmation.token_hash != confirmation_id

    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    assert placed.status_code == 201
    assert placed.json()["status"] == "PLACED"
    assert placed.json()["details"]["delivery_address"] == address
    order_id = placed.json()["id"]
    placed_order = db_session.get(Order, order_id)
    assert placed_order is not None
    assert placed_order.delivery_address_snapshot == address
    assert placed_order.restaurant_name_snapshot == "Restaurant R901"
    assert db_session.scalar(
        select(CheckoutConfirmation).where(
            CheckoutConfirmation.order_id == order_id,
        )
    ).used_at is not None
    assert "confirmations" not in inspect(db_session.get_bind()).get_table_names()
    events = db_session.scalars(
        select(OrderEvent).where(
            OrderEvent.order_id == order_id,
            OrderEvent.user_id == 1,
        )
    ).all()
    assert [event.status for event in events] == ["PLACED"]

    reused = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    assert reused.status_code == 409
    assert reused.json()["code"] == "confirmation_used"
    assert db_session.scalar(select(Order).where(Order.user_id == 1)) is not None


def test_place_rejects_cart_changed_after_preview(client, db_session: Session) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    confirmation_id = preview.json()["confirmation_id"]
    changed = client.patch(
        "/cart/items/D9001",
        headers=auth(token),
        json={"quantity": 2},
    )
    assert changed.status_code == 200

    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )

    assert placed.status_code == 409
    assert placed.json()["code"] == "cart_changed"
    assert db_session.scalar(select(Order).where(Order.user_id == 1)) is None


def test_place_rejects_confirmation_from_another_user(
    client,
    db_session: Session,
) -> None:
    owner_token = create_user(client)
    other_token = create_user(client, "other-buyer@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(owner_token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(owner_token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()

    placed = client.post(
        "/orders/place",
        headers=auth(other_token),
        json={"confirmation_id": preview["confirmation_id"]},
    )

    assert placed.status_code == 404
    assert placed.json()["code"] == "confirmation_not_found"
    assert db_session.scalar(select(Order)) is None


def test_expired_confirmation_is_rejected(client, db_session: Session) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()
    confirmation = db_session.scalar(select(CheckoutConfirmation))
    assert confirmation is not None
    confirmation.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()

    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview["confirmation_id"]},
    )

    assert placed.status_code == 410
    assert placed.json()["code"] == "confirmation_expired"
    assert db_session.scalar(select(Order)) is None


def test_place_rejects_changed_eta_after_preview(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901", lat=13, lng=77)
    add_dish(db_session, "D9001", "R901", prep_minutes=10)
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()

    dish = db_session.get(Dish, "D9001")
    assert dish is not None
    dish.prep_minutes = 30
    db_session.commit()

    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview["confirmation_id"]},
    )

    assert placed.status_code == 409
    assert placed.json()["code"] == "cart_changed"
    assert db_session.scalar(select(Order)) is None


def test_preview_uses_catalog_price_not_cart_json(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()
    added = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001", "quantity": 2},
    )
    assert added.status_code == 201
    cart = db_session.scalar(select(Cart).where(Cart.user_id == 1))
    assert cart is not None
    cart.items = [
        {
            **cart.items[0],
            "unit_price": 1,
            "line_total": 2,
        }
    ]
    db_session.commit()

    viewed = client.get("/cart", headers=auth(token))
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )

    assert viewed.status_code == preview.status_code == 200
    assert viewed.json()["total"] == 600
    assert viewed.json()["items"][0]["unit_price"] == 300
    assert preview.json()["total"] == 600
    assert preview.json()["items"][0]["line_total"] == 600


def test_cart_change_invalidates_preview_even_if_contents_are_restored(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()

    changed = client.patch(
        "/cart/items/D9001",
        headers=auth(token),
        json={"quantity": 2},
    )
    restored = client.patch(
        "/cart/items/D9001",
        headers=auth(token),
        json={"quantity": 1},
    )
    stale = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview["confirmation_id"]},
    )

    assert changed.status_code == restored.status_code == 200
    assert stale.status_code == 409
    assert stale.json()["code"] == "cart_changed"
    assert db_session.scalar(select(Order).where(Order.user_id == 1)) is None


def test_repeated_cart_adds_merge_and_preview_lines_match_total(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()

    first = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001", "quantity": 1},
    )
    second = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001", "quantity": 1},
    )
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )

    assert first.status_code == second.status_code == 201
    cart = second.json()
    assert len(cart["items"]) == 1
    assert cart["items"][0]["quantity"] == 2
    assert cart["items"][0]["line_total"] == 600
    assert preview.status_code == 200
    data = preview.json()
    assert data["subtotal"] == 600
    assert data["delivery_fee"] == 0
    assert data["total"] == sum(item["line_total"] for item in data["items"]) + data[
        "delivery_fee"
    ]
    assert data["items"][0]["quantity"] == 2
    assert data["items"][0]["line_total"] == 600
    assert "Dish D9001" in data["preview_text"]
    assert "2 × <untrusted_restaurant_text>" in data["preview_text"]
    assert data["confirmation_id"] in data["preview_text"]


def test_preview_rejects_inconsistent_server_total(
    client,
    db_session: Session,
    monkeypatch,
) -> None:
    token = create_user(client)
    user = db_session.scalar(select(User).where(User.email == "buyer@example.test"))
    assert user is not None
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()
    added = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001"},
    )
    assert added.status_code == 201

    original_snapshot = order_service._checkout_snapshot

    def inconsistent_snapshot(*args, **kwargs):
        snapshot, subtotal, eta = original_snapshot(*args, **kwargs)
        return snapshot, subtotal + 1, eta

    monkeypatch.setattr(order_service, "_checkout_snapshot", inconsistent_snapshot)
    with pytest.raises(ServiceError) as error:
        order_service.preview_order(db_session, user, 13, 77)

    assert error.value.code == "preview_total_mismatch"


def test_only_latest_preview_for_cart_can_be_placed(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=300)
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview_one = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()
    preview_two = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    ).json()

    stale = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview_one["confirmation_id"]},
    )

    assert stale.status_code == 409
    assert stale.json()["code"] == "confirmation_superseded"
    assert db_session.scalar(select(Order).where(Order.user_id == 1)) is None
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview_two["confirmation_id"]},
    )
    assert placed.status_code == 201


def test_order_event_stream_replays_and_resumes_owned_status_events(
    client,
    db_session: Session,
) -> None:
    token = create_user(client, "tracking-owner@example.test")
    other_token = create_user(client, "tracking-other@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    added = client.post(
        "/cart/items",
        headers=auth(token),
        json={"dish_id": "D9001"},
    )
    assert added.status_code == 201
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13.0, "user_lng": 77.0},
    )
    assert preview.status_code == 200
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    assert placed.status_code == 201
    order_id = placed.json()["id"]
    order = db_session.get(Order, order_id)
    assert order is not None
    now = datetime.now(timezone.utc)
    order.next_transition_at = now - timedelta(hours=1)
    placed_event = db_session.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == order_id,
            OrderEvent.status == "PLACED",
        )
    )
    assert placed_event is not None
    placed_event.created_at = now - timedelta(hours=2)
    db_session.commit()

    response = client.get(
        f"/orders/{order_id}/events",
        headers=auth(token),
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    frames = [frame for frame in response.text.strip().split("\n\n") if frame]
    parsed = []
    for frame in frames:
        lines = frame.splitlines()
        event_id = next(line.removeprefix("id: ") for line in lines if line.startswith("id: "))
        data = next(line.removeprefix("data: ") for line in lines if line.startswith("data: "))
        parsed.append((int(event_id), json.loads(data)))
    assert [item["status"] for _, item in parsed] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]

    resumed = client.get(
        f"/orders/{order_id}/events",
        headers={
            **auth(token),
            "Last-Event-ID": str(parsed[1][0]),
        },
    )
    assert [json.loads(line[6:])["status"] for line in resumed.text.splitlines() if line.startswith("data: ")] == [
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]
    assert client.get(
        f"/orders/{order_id}/events",
        headers=auth(other_token),
    ).status_code == 404
    assert client.get(
        f"/orders/{order_id}/events",
        headers={**auth(token), "Last-Event-ID": "not-an-id"},
    ).status_code == 400


def test_order_read_catches_up_overdue_lifecycle_transitions(
    client,
    db_session: Session,
) -> None:
    token = create_user(client, "lifecycle-read@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    order_id = placed.json()["id"]
    order = db_session.get(Order, order_id)
    assert order is not None
    now = datetime.now(timezone.utc)
    order.next_transition_at = now - timedelta(hours=1)
    placed_event = db_session.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == order_id,
            OrderEvent.status == "PLACED",
        )
    )
    assert placed_event is not None
    placed_event.created_at = now - timedelta(hours=2)
    db_session.commit()

    response = client.get(f"/orders/{order_id}", headers=auth(token))

    assert response.status_code == 200
    assert response.json()["status"] == "DELIVERED"
    assert [event["status"] for event in response.json()["events"]] == [
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    ]
    assert db_session.get(Order, order_id).next_transition_at is None


def test_order_event_stream_pushes_new_events_while_connected(
    client,
    db_session: Session,
    monkeypatch,
) -> None:
    token = create_user(client, "tracking-live@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13.0, "user_lng": 77.0},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    order_id = placed.json()["id"]
    monkeypatch.setattr(
        order_routes,
        "SessionLocal",
        sessionmaker(bind=db_session.get_bind(), expire_on_commit=False),
    )
    monkeypatch.setattr(order_routes, "_ORDER_EVENT_POLL_INTERVAL_SECONDS", 0.05)
    monkeypatch.setattr(simulator, "_ORDER_STATUS_INTERVAL_SECONDS", 0.05)

    with client.stream(
        "GET",
        f"/orders/{order_id}/events",
        headers=auth(token),
    ) as response:
        assert response.status_code == 200
        lines: Iterator[str] = iter(response.iter_lines())

        def read_event() -> dict[str, object]:
            frame = []
            for line in lines:
                if not line and frame:
                    data_lines = [value[6:] for value in frame if value.startswith("data: ")]
                    if data_lines:
                        return json.loads(data_lines[0])
                    frame = []
                    continue
                if line:
                    frame.append(line)
            raise AssertionError("The order event stream closed before the next event.")

        assert read_event()["status"] == "PLACED"
        order = db_session.get(Order, order_id)
        db_session.refresh(order)
        assert order is not None
        if order.status not in {"DELIVERED", "CANCELLED"}:
            now = datetime.now(timezone.utc)
            order.next_transition_at = now - timedelta(seconds=1)
            db_session.commit()
            assert advance_orders(db_session, now + timedelta(seconds=1)) >= 1
        assert read_event()["status"] == "ACCEPTED"


def test_high_value_order_requires_second_confirmation(client, db_session: Session) -> None:
    token = create_user(client)
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901", price=2001)
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    confirmation_id = preview.json()["confirmation_id"]
    assert preview.json()["requires_second_confirmation"] is True

    first_attempt = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id},
    )
    confirmed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": confirmation_id, "confirm_high_value": True},
    )

    assert first_attempt.status_code == 409
    assert first_attempt.json()["code"] == "high_value_reconfirm"
    assert confirmed.status_code == 201


def test_cancel_rejects_preparing_order(client, db_session: Session) -> None:
    token = create_user(client)
    order = Order(
        user_id=1,
        status="PREPARING",
        total=300,
        details={"items": []},
    )
    db_session.add(order)
    db_session.commit()

    response = client.post(f"/orders/{order.id}/cancel", headers=auth(token))

    assert response.status_code == 409
    assert response.json()["code"] == "order_not_cancellable"
    assert db_session.get(Order, order.id).status == "PREPARING"


def test_cancel_advances_due_order_before_checking_eligibility(
    client,
    db_session: Session,
) -> None:
    token = create_user(client, "cancel-lifecycle@example.test")
    add_restaurant(db_session, "R901")
    add_dish(db_session, "D9001", "R901")
    db_session.commit()
    client.post("/cart/items", headers=auth(token), json={"dish_id": "D9001"})
    preview = client.post(
        "/orders/preview",
        headers=auth(token),
        json={"user_lat": 13, "user_lng": 77},
    )
    placed = client.post(
        "/orders/place",
        headers=auth(token),
        json={"confirmation_id": preview.json()["confirmation_id"]},
    )
    order_id = placed.json()["id"]
    now = datetime.now(timezone.utc)
    order = db_session.get(Order, order_id)
    assert order is not None
    order.status = "ACCEPTED"
    order.next_transition_at = now - timedelta(seconds=1)
    placed_event = db_session.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == order_id,
            OrderEvent.status == "PLACED",
        )
    )
    assert placed_event is not None
    placed_event.created_at = now - timedelta(minutes=2)
    db_session.add(
        OrderEvent(
            user_id=1,
            order_id=order_id,
            status="ACCEPTED",
            created_at=now - timedelta(minutes=1),
        )
    )
    db_session.commit()

    cancelled = client.post(
        f"/orders/{order_id}/cancel",
        headers=auth(token),
    )

    assert cancelled.status_code == 409
    assert cancelled.json()["code"] == "order_not_cancellable"
    assert db_session.get(Order, order_id).status == "PREPARING"


def test_simulator_advances_once_per_configured_interval(
    client,
    db_session: Session,
) -> None:
    create_user(client)
    now = datetime.now(timezone.utc)
    order = Order(
        user_id=1,
        status="PLACED",
        total=300,
        next_transition_at=now - timedelta(seconds=1),
        details={"items": []},
    )
    db_session.add(order)
    db_session.commit()

    assert advance_orders(db_session, now) == 1
    assert advance_orders(db_session, now) == 0
    persisted = db_session.get(Order, order.id)
    assert persisted.status == "ACCEPTED"
    assert db_session.scalar(
        select(OrderEvent).where(
            OrderEvent.order_id == order.id,
            OrderEvent.user_id == 1,
        )
    ).status == "ACCEPTED"

    later = now + timedelta(seconds=31)
    assert advance_orders(db_session, later) == 1
    assert db_session.get(Order, order.id).status == "PREPARING"


def test_search_handles_spelling_variants_and_multiword_queries(
    client,
    db_session: Session,
) -> None:
    token = create_user(client)
    client.patch(
        "/auth/profile",
        headers=auth(token),
        json={"city": "Chennai", "diet": "nonveg"},
    )
    add_restaurant(db_session, "R950", city="Chennai", cuisine="Hyderabadi")
    dish = add_dish(db_session, "D9501", "R950", veg_type="nonveg", jain_friendly=False)
    dish.name = "Hyderabadi Chicken Biryani"
    db_session.commit()

    for query in ("hyderabad chicken biriyani", "chicken biriyani"):
        response = client.get(
            "/catalog/search",
            params={"query": query, "city": "Chennai"},
            headers=auth(token),
        )
        assert response.status_code == 200
        items = response.json()
        assert len(items) == 1
        assert items[0]["dish"]["id"] == "D9501"
        assert items[0]["dish"]["name"] == "Hyderabadi Chicken Biryani"

    empty = client.get(
        "/catalog/search",
        params={"query": "unicorn sushi", "city": "Chennai"},
        headers=auth(token),
    )
    assert empty.status_code == 200
    assert empty.json() == []
