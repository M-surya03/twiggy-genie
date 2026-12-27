import asyncio
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.models import AccessToken, Dish, GroupItem, Restaurant, User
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
    user, token = _setup_user_and_menu(db_session, diet="nonveg")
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
        headers={"Authorization": f"Bearer {token}"},
    )
    assert added.status_code == 200
    assert added.json()["total"] == 640
    assert added.json()["items"][0]["added_by"] == "Alex"
    group_item = db_session.scalar(
        select(GroupItem).where(GroupItem.group_id == group["id"])
    )
    assert group_item is not None
    assert group_item.added_by_user_id == user.id

    synced = client.post(
        f"/groups/{group['id']}/sync-cart",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert synced.status_code == 200
    assert synced.json()["total"] == 640
    assert synced.json()["items"][0]["dish_id"] == "D9802"
    assert synced.json()["items"][0]["quantity"] == 2


def test_shared_group_view_is_public_but_contributions_require_profile_checks(
    client: TestClient,
    db_session: Session,
) -> None:
    _, host_token = _setup_user_and_menu(db_session, diet="nonveg")
    created = client.post(
        "/groups",
        json={"name": "Profile checks", "city": "Chennai"},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    share_code = created.json()["share_code"]
    assert client.get(f"/groups/shared/{share_code}").status_code == 200
    assert client.post(
        f"/groups/shared/{share_code}/items",
        json={"dish_id": "D9801", "added_by": "Guest", "quantity": 1},
    ).status_code == 401

    from twiggy.auth import create_access_token, hash_password

    veg_member = User(
        email=f"veg-member-{uuid4().hex}@example.test",
        password_hash=hash_password("correct-horse-battery"),
        diet="veg",
        allergens=[],
        city="Chennai",
    )
    veg_token, veg_token_hash = create_access_token()
    db_session.add(veg_member)
    db_session.flush()
    db_session.add(AccessToken(user_id=veg_member.id, token_hash=veg_token_hash))
    db_session.commit()

    diet_block = client.post(
        f"/groups/shared/{share_code}/items",
        json={"dish_id": "D9802", "added_by": "Veg member", "quantity": 1},
        headers={"Authorization": f"Bearer {veg_token}"},
    )
    assert diet_block.status_code == 422
    assert "diet_conflict" in str(diet_block.json())

    allergen_dish = Dish(
        id="D9803",
        restaurant_id="R980",
        name="Nutty Grill Chicken",
        veg_type="nonveg",
        jain_friendly=False,
        spice_level=2,
        allergens=["peanut"],
        price=240,
        prep_minutes=15,
        rating=4.2,
    )
    db_session.add(allergen_dish)
    db_session.commit()
    veg_member.diet = "nonveg"
    veg_member.allergens = ["peanut"]
    db_session.commit()

    allergen_block = client.post(
        f"/groups/shared/{share_code}/items",
        json={"dish_id": "D9803", "added_by": "Allergic member", "quantity": 1},
        headers={"Authorization": f"Bearer {veg_token}"},
    )
    assert allergen_block.status_code == 422
    assert "allergen_conflict" in str(allergen_block.json())
    assert db_session.scalar(
        select(GroupItem).where(GroupItem.group_id == created.json()["id"])
    ) is None


def test_group_sync_guardrail_failure_keeps_the_host_cart_unchanged(
    client: TestClient,
    db_session: Session,
) -> None:
    _, host_token = _setup_user_and_menu(db_session, diet="veg")
    host_headers = {"Authorization": f"Bearer {host_token}"}
    assert client.post(
        "/cart/items",
        headers=host_headers,
        json={"dish_id": "D9801", "quantity": 1},
    ).status_code == 201
    group = client.post(
        "/groups",
        headers=host_headers,
        json={"name": "Guarded group", "city": "Chennai"},
    ).json()

    from twiggy.auth import create_access_token, hash_password

    member = User(
        email=f"nonveg-member-{uuid4().hex}@example.test",
        password_hash=hash_password("correct-horse-battery"),
        diet="nonveg",
        allergens=[],
        city="Chennai",
    )
    member_token, member_token_hash = create_access_token()
    db_session.add(member)
    db_session.flush()
    db_session.add(AccessToken(user_id=member.id, token_hash=member_token_hash))
    db_session.commit()
    added = client.post(
        f"/groups/shared/{group['share_code']}/items",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"dish_id": "D9802", "added_by": "Member", "quantity": 1},
    )
    assert added.status_code == 200

    sync = client.post(
        f"/groups/{group['id']}/sync-cart",
        headers=host_headers,
    )

    assert sync.status_code == 422
    cart = client.get("/cart", headers=host_headers).json()
    assert [(item["dish_id"], item["quantity"]) for item in cart["items"]] == [
        ("D9801", 1)
    ]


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
