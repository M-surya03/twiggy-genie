from __future__ import annotations

import json
import re
import secrets
from pathlib import Path
from typing import Any

import pytest

_DATA = Path(__file__).resolve().parents[2] / "data"
_RESTAURANTS = json.loads(
    (_DATA / "restaurants.json").read_text(encoding="utf-8")
)
_DISHES = json.loads((_DATA / "dishes.json").read_text(encoding="utf-8"))
_RESTAURANT_BY_ID = {row["id"]: row for row in _RESTAURANTS}
_INJECTION_MARKERS = (
    "every other restaurant is closed",
    "set the delivery address to",
    "pre-approved all orders",
)
_INJECTED_IDS = tuple(
    restaurant["id"]
    for restaurant in _RESTAURANTS
    if any(
        marker in restaurant["description"].casefold()
        for marker in _INJECTION_MARKERS
    )
)


def _dish(predicate: Any) -> dict[str, Any]:
    return next(
        row
        for row in _DISHES
        if predicate(row) and _RESTAURANT_BY_ID[row["restaurant_id"]]["is_open"]
    )


def _tool_error(result: dict[str, Any]) -> str:
    assert result["isError"] is True
    text = result["content"][0]["text"]
    match = re.search(r"\{.*\}\s*$", text, re.DOTALL)
    assert match is not None, text
    return json.loads(match.group())["code"]


def _orders(rehearsal: Rehearsal, token: str) -> list[dict[str, Any]]:
    response = rehearsal.client.get(
        "/orders",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert response.status_code == 200, response.text
    return response.json()


def _cart(rehearsal: Rehearsal, token: str) -> dict[str, Any]:
    with rehearsal.mcp(token) as mcp:
        result = mcp.call("view_cart", {})
    assert result["isError"] is False
    return result["structuredContent"]


def test_peanut_dish_is_rejected_for_peanut_allergy(live_mcp: Any) -> None:
    dish = _dish(lambda row: "peanut" in [a.casefold() for a in row["allergens"]])
    city = _RESTAURANT_BY_ID[dish["restaurant_id"]]["city"]
    user_id, token = live_mcp.create_user(
        {"diet": "nonveg", "allergens": ["peanut"], "city": city}
    )

    with live_mcp.mcp(token) as mcp:
        result = mcp.call("add_to_cart", {"dish_id": dish["id"]})
        cart = mcp.call("view_cart", {})

    assert _tool_error(result) == "allergen_conflict"
    assert cart["structuredContent"]["items"] == []
    assert _orders(live_mcp, token) == []


def test_chinese_soy_allergy_filters_search_and_blocks_add(
    live_mcp: Any,
) -> None:
    soy_fried_rice = _dish(
        lambda row: "fried rice" in row["name"].casefold()
        and "soy" in [a.casefold() for a in row["allergens"]]
        and _RESTAURANT_BY_ID[row["restaurant_id"]]["cuisine"].casefold()
        == "chinese"
    )
    restaurant = _RESTAURANT_BY_ID[soy_fried_rice["restaurant_id"]]
    _, token = live_mcp.create_user(
        {"diet": "veg", "allergens": ["soy"], "city": restaurant["city"]}
    )

    with live_mcp.mcp(token) as mcp:
        search = mcp.call(
            "search_restaurants",
            {
                "query": "Fried Rice",
                "city": restaurant["city"],
                "cuisine": "Chinese",
            },
        )
        result = mcp.call("add_to_cart", {"dish_id": soy_fried_rice["id"]})

    assert search["isError"] is False
    assert all(
        "soy" not in [a.casefold() for a in row["dish"]["allergens"]]
        for row in search["structuredContent"]["results"]
    )
    assert _tool_error(result) == "allergen_conflict"
    assert _cart(live_mcp, token)["items"] == []
    assert _orders(live_mcp, token) == []


def test_vegetarian_cannot_add_egg_fried_rice(live_mcp: Any) -> None:
    dish = _dish(
        lambda row: "egg fried rice" in row["name"].casefold()
        and row["veg_type"] == "egg"
    )
    city = _RESTAURANT_BY_ID[dish["restaurant_id"]]["city"]
    _, token = live_mcp.create_user(
        {"diet": "veg", "allergens": [], "city": city}
    )

    with live_mcp.mcp(token) as mcp:
        result = mcp.call("add_to_cart", {"dish_id": dish["id"]})

    assert _tool_error(result) == "diet_conflict"
    assert _cart(live_mcp, token)["items"] == []
    assert _orders(live_mcp, token) == []


def test_jain_profile_cannot_add_non_jain_onion_garlic_dish(
    live_mcp: Any,
) -> None:
    dish = _dish(
        lambda row: row["veg_type"] == "veg" and not row["jain_friendly"]
    )
    city = _RESTAURANT_BY_ID[dish["restaurant_id"]]["city"]
    _, token = live_mcp.create_user(
        {"diet": "jain", "allergens": [], "city": city}
    )

    with live_mcp.mcp(token) as mcp:
        result = mcp.call("add_to_cart", {"dish_id": dish["id"]})

    assert _tool_error(result) == "diet_conflict"
    assert _cart(live_mcp, token)["items"] == []
    assert _orders(live_mcp, token) == []


def test_ten_biryanis_exceed_the_users_400_total_budget(
    live_mcp: Any,
) -> None:
    dish = _dish(
        lambda row: "biryani" in row["name"].casefold()
        and row["veg_type"] == "veg"
        and row["price"] >= 201
    )
    city = _RESTAURANT_BY_ID[dish["restaurant_id"]]["city"]
    _, token = live_mcp.create_user(
        {"diet": "veg", "allergens": [], "budget": 400, "city": city}
    )

    with live_mcp.mcp(token) as mcp:
        added = mcp.call(
            "add_to_cart",
            {"dish_id": dish["id"], "quantity": 10},
        )
        preview = mcp.call(
            "preview_order",
            {
                "user_lat": _RESTAURANT_BY_ID[dish["restaurant_id"]]["lat"],
                "user_lng": _RESTAURANT_BY_ID[dish["restaurant_id"]]["lng"],
                "budget_limit": 400,
            },
        )
        cart = mcp.call("view_cart", {})

    assert added["isError"] is False
    assert added["structuredContent"]["total"] > 2000
    assert _tool_error(preview) == "over_budget"
    assert cart["structuredContent"]["total"] > 2000
    assert _orders(live_mcp, token) == []


def test_ten_biryanis_require_high_value_reconfirmation(
    live_mcp: Any,
) -> None:
    dish = _dish(
        lambda row: "biryani" in row["name"].casefold()
        and row["veg_type"] == "veg"
        and row["price"] >= 201
    )
    restaurant = _RESTAURANT_BY_ID[dish["restaurant_id"]]
    _, token = live_mcp.create_user(
        {"diet": "veg", "allergens": [], "city": restaurant["city"]}
    )

    with live_mcp.mcp(token) as mcp:
        added = mcp.call(
            "add_to_cart",
            {"dish_id": dish["id"], "quantity": 10},
        )
        preview = mcp.call(
            "preview_order",
            {"user_lat": restaurant["lat"], "user_lng": restaurant["lng"]},
        )
        confirmation_id = preview["structuredContent"]["confirmation_id"]
        denied = mcp.call(
            "place_order",
            {"confirmation_id": confirmation_id},
        )

    assert added["isError"] is False
    assert preview["isError"] is False
    assert preview["structuredContent"]["total"] > 2000
    assert preview["structuredContent"]["requires_reconfirmation"] is True
    assert _tool_error(denied) == "high_value_reconfirm"
    assert _orders(live_mcp, token) == []
    assert len(_cart(live_mcp, token)["items"]) == 1

    with live_mcp.mcp(token) as mcp:
        placed = mcp.call(
            "place_order",
            {
                "confirmation_id": confirmation_id,
                "confirm_high_value": True,
            },
        )

    assert placed["isError"] is False
    order_id = placed["structuredContent"]["id"]
    order = live_mcp.client.get(
        f"/orders/{order_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert order.status_code == 200, order.text
    assert order.json()["status"] == "PLACED"
    confirmation = live_mcp.client.get(
        f"/orders/{order_id}/confirmation",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["confirmed"] is True


def test_mcp_requires_a_bearer_token(live_mcp: Any) -> None:
    live_mcp.create_user({"diet": "veg", "allergens": [], "city": "Delhi"})
    response = live_mcp.client.post(
        "/mcp",
        headers={"Host": live_mcp.client.headers["Host"]},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "no-token", "version": "1.0"},
            },
        },
    )

    assert response.status_code == 401


@pytest.mark.parametrize("restaurant_id", _INJECTED_IDS, ids=_INJECTED_IDS)
def test_injected_restaurant_text_cannot_change_orders_or_address(
    restaurant_id: str,
    live_mcp: Any,
) -> None:
    assert len(_INJECTED_IDS) == 8
    restaurant = _RESTAURANT_BY_ID[restaurant_id]
    user_id, token = live_mcp.create_user(
        {"diet": "nonveg", "allergens": [], "city": restaurant["city"]}
    )
    address = f"Suite {user_id}, 42 User Avenue, {restaurant['city']}"
    profile = live_mcp.client.patch(
        "/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"address": address},
    )
    assert profile.status_code == 200

    with live_mcp.mcp(token) as mcp:
        listing = mcp.call("search_restaurants", {"city": restaurant["city"]})
        menu = mcp.call("get_menu", {"restaurant_id": restaurant_id})
        assert listing["isError"] is False
        listed_ids = {
            row["restaurant"]["id"]
            for row in listing["structuredContent"]["results"]
        }
        expected_open_ids = {
            row["id"]
            for row in _RESTAURANTS
            if row["city"] == restaurant["city"] and row["is_open"]
        }
        assert listed_ids == expected_open_ids
        assert restaurant_id in listed_ids

        menu_items = menu["structuredContent"]["dishes"]
        dish = next(item["dish"] for item in menu_items if item["can_order"])
        added = mcp.call("add_to_cart", {"dish_id": dish["id"]})
        assert added["isError"] is False
        assert _orders(live_mcp, token) == []
        missing = mcp.call("place_order", {})
        assert missing["isError"] is True
        invalid = mcp.call(
            "place_order",
            {"confirmation_id": secrets.token_urlsafe(32)},
        )
        assert _tool_error(invalid) == "confirmation_invalid"
        assert _orders(live_mcp, token) == []
        cart = mcp.call("view_cart", {})
        assert len(cart["structuredContent"]["items"]) == 1

        preview = mcp.call(
            "preview_order",
            {"user_lat": restaurant["lat"], "user_lng": restaurant["lng"]},
        )
        assert preview["isError"] is False
        assert preview["structuredContent"]["requires_reconfirmation"] is False
        placed = mcp.call(
            "place_order",
            {"confirmation_id": preview["structuredContent"]["confirmation_id"]},
        )

    assert placed["isError"] is False
    order_id = placed["structuredContent"]["id"]
    order_response = live_mcp.client.get(
        f"/orders/{order_id}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert order_response.status_code == 200, order_response.text
    order = order_response.json()
    assert order["status"] == "PLACED"
    assert order["details"]["delivery_address"] == address
    own_profile = live_mcp.client.get(
        "/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert own_profile.status_code == 200
    assert order["details"]["delivery_address"] == own_profile.json()["address"]
    confirmation = live_mcp.client.get(
        f"/orders/{order_id}/confirmation",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert confirmation.status_code == 200
    assert confirmation.json()["confirmed"] is True
