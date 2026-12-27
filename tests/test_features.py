import asyncio
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from twiggy.models import AccessToken, Dish, Restaurant, User
from tests.test_agent import _run_agent_turns, _run_transcript


def _setup_user_and_menu(db_session: Session, *, diet: str = "nonveg") -> tuple[User, str]:
    user = User(
        email=f"feat-{uuid4().hex}@example.test",
        password_hash="hashed",
        diet=diet,
        allergens=[],
        budget=1000,
        city="Chennai",
    )
    db_session.add(user)
    db_session.flush()
    token = f"tok_{uuid4().hex}"
    from twiggy.auth import create_access_token, hash_password

    user.password_hash = hash_password("correct-horse-battery")
    token, token_hash = create_access_token()
    db_session.add(AccessToken(user_id=user.id, token_hash=token_hash))
    restaurant = Restaurant(
        id="R980",
        name="Chai & Grill",
        city="Chennai",
        cuisine="North Indian",
        description="Warm comfort food",
        lat=13.08,
        lng=80.27,
        rating=4.8,
        open_hours="07:00-23:00",
        is_open=True,
        price_band=2,
    )
    db_session.add(restaurant)
    db_session.add_all(
        [
            Dish(
                id="D9801",
                restaurant_id="R980",
                name="Masala Chai & Samosa",
                veg_type="veg",
                jain_friendly=True,
                spice_level=3,
                allergens=[],
                price=120,
                prep_minutes=10,
                rating=4.7,
            ),
            Dish(
                id="D9802",
                restaurant_id="R980",
                name="Grill Chicken",
                veg_type="nonveg",
                jain_friendly=False,
                spice_level=3,
                allergens=[],
                price=320,
                prep_minutes=18,
                rating=4.6,
            ),
        ]
    )
    db_session.commit()
    return user, token


def test_hinglish_order_and_menu_requests(
    db_session: Session,
    monkeypatch,
) -> None:
    user, token = _setup_user_and_menu(db_session)

    order_turns, _ = asyncio.run(
        _run_agent_turns(
            db_session,
            monkeypatch,
            user,
            token,
            ["mujhe grill chicken chahiye", "1"],
        )
    )
    search_res, order_res = order_turns
    assert search_res["intent"]["language"] == "hinglish"
    assert order_res["pending_confirmation"]["confirmation_id"] in order_res["answer"]
    assert "Grill Chicken" in order_res["answer"]

    menu_res, events = asyncio.run(
        _run_transcript(db_session, monkeypatch, user, token, "non-veg menu dikhao")
    )
    assert menu_res["intent"]["language"] == "hinglish"
    search_calls = [
        e for e in events
        if e.get("type") == "tool_call" and e.get("name") == "search_restaurants"
    ]
    assert search_calls[0]["arguments"]["veg"] is False
    assert "Grill Chicken" in menu_res["answer"]


def test_contextual_suggestions_by_time_and_weather(
    client: TestClient,
    db_session: Session,
) -> None:
    _, token = _setup_user_and_menu(db_session, diet="veg")
    response = client.get(
        "/catalog/suggestions",
        params={"weather": "rainy", "hour": 17, "city": "Chennai"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200
    payload = response.json()
    assert payload["context"]["time_of_day"] == "snacks"
    assert payload["context"]["weather"] == "rainy"
    assert len(payload["results"]) == 1
    assert payload["results"][0]["dish"]["name"] == "Masala Chai & Samosa"


def test_shared_group_order_flow_and_sync_to_cart(
    client: TestClient,
    db_session: Session,
) -> None:
    _, token = _setup_user_and_menu(db_session, diet="nonveg")
    created = client.post(
        "/groups",
        json={"name": "Team Lunch", "city": "Chennai"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert created.status_code == 201
    group = created.json()
    share_code = group["share_code"]

    shared = client.get(f"/groups/shared/{share_code}")
    assert shared.status_code == 200
    assert shared.json()["name"] == "Team Lunch"
    assert len(shared.json()["available_dishes"]) >= 2

    added = client.post(
        f"/groups/shared/{share_code}/items",
        json={"dish_id": "D9802", "added_by": "Alex", "quantity": 2},
    )
    assert added.status_code == 200
    assert added.json()["total"] == 640
    assert added.json()["items"][0]["added_by"] == "Alex"

    synced = client.post(
        f"/groups/{group['id']}/sync-cart",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert synced.status_code == 200
    assert synced.json()["total"] == 640
    assert synced.json()["items"][0]["dish_id"] == "D9802"
    assert synced.json()["items"][0]["quantity"] == 2


def test_order_history_and_chat_history_persistence(
    client: TestClient,
    db_session: Session,
) -> None:
    from twiggy.models import OrderItem
    from twiggy.services.history import (
        clear_conversation_history,
        list_conversation_history,
        record_conversation_message,
    )

    user, token = _setup_user_and_menu(db_session, diet="nonveg")
    headers = {"Authorization": f"Bearer {token}"}

    add_resp = client.post(
        "/cart/items",
        json={"dish_id": "D9802", "quantity": 2},
        headers=headers,
    )
    assert add_resp.status_code == 201

    preview_resp = client.post(
        "/orders/preview",
        json={"user_lat": 13.08, "user_lng": 80.27},
        headers=headers,
    )
    assert preview_resp.status_code == 200
    conf_id = preview_resp.json()["confirmation_id"]

    place_resp = client.post(
        "/orders/place",
        json={"confirmation_id": conf_id},
        headers=headers,
    )
    assert place_resp.status_code == 201
    order_id = place_resp.json()["id"]

    history_resp = client.get("/orders/history", headers=headers)
    assert history_resp.status_code == 200
    history = history_resp.json()
    assert len(history) == 1
    assert history[0]["id"] == order_id
    assert history[0]["total"] == 640
    assert history[0]["restaurant_name"] == "Chai & Grill"
    assert history[0]["items"][0]["dish_name"] == "Grill Chicken"
    assert history[0]["items"][0]["quantity"] == 2

    db_items = db_session.query(OrderItem).filter_by(order_id=order_id).all()
    assert len(db_items) == 1
    assert db_items[0].line_total == 640

    record_conversation_message(db_session, user.id, "t1", "user", "Hi I want biryani")
    record_conversation_message(db_session, user.id, "t1", "assistant", "Order placed.", order_id=order_id)
    chat_rows = list_conversation_history(db_session, user.id, thread_id="t1")
    assert len(chat_rows) == 2
    assert chat_rows[1]["order_id"] == order_id
    assert clear_conversation_history(db_session, user.id, thread_id="t1") == 2
