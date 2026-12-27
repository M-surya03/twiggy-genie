from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.orm import Session

from evals.checker import check_case
from evals.run import _consume_stream, _selected_cases
from twiggy.auth import create_access_token, hash_access_token, hash_password
from twiggy.main import app
from twiggy.models import AccessToken, Cart, Dish, Order, Restaurant, User
from twiggy.routes import eval_routes, voice_routes
from twiggy.routes.voice_routes import AgentConfirmationRequest
from twiggy.settings import settings


def _eval_profile() -> dict[str, Any]:
    return {
        "diet": "veg",
        "allergens": ["peanut"],
        "budget": 300,
        "city": "Bengaluru",
    }


def test_eval_token_endpoint_is_disabled_without_ephemeral_key(
    client: TestClient,
) -> None:
    response = client.post("/api/eval/token", json=_eval_profile())

    assert response.status_code == 404


def test_production_eval_token_endpoint_is_disabled_without_flag(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enable_eval_endpoint", False)

    response = client.post("/api/eval/token", json=_eval_profile())

    assert response.status_code == 404


def test_eval_token_endpoint_requires_key_and_stores_only_token_hash(
    client: TestClient,
    db_session: Session,
    monkeypatch,
) -> None:
    monkeypatch.setattr(app.state, "eval_api_key", "test-only-key", raising=False)
    unauthorized = client.post(
        "/api/eval/token",
        headers={"X-Eval-Key": "wrong-key"},
        json=_eval_profile(),
    )
    assert unauthorized.status_code == 401

    response = client.post(
        "/api/eval/token",
        headers={"X-Eval-Key": "test-only-key"},
        json=_eval_profile(),
    )

    assert response.status_code == 201
    body = response.json()
    stored = db_session.query(AccessToken).filter_by(user_id=body["user_id"]).one()
    assert stored.token_hash == hash_access_token(body["access_token"])
    assert stored.token_hash != body["access_token"]
    profile = client.get(
        "/auth/profile",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert profile.status_code == 200
    assert profile.json()["city"] == "Bengaluru"


def test_public_eval_token_endpoint_is_opt_in_and_rate_limited(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    limiter = eval_routes._EVAL_TOKEN_RATE_LIMITER
    limiter.clear()
    monkeypatch.setattr(settings, "app_env", "production")
    monkeypatch.setattr(settings, "enable_eval_endpoint", True)
    monkeypatch.setattr(limiter, "max_attempts", 1)
    try:
        accepted = client.post("/api/eval/token", json=_eval_profile())
        limited = client.post("/api/eval/token", json=_eval_profile())
    finally:
        limiter.clear()

    assert accepted.status_code == 201
    assert limited.status_code == 429


def test_eval_token_disabled_returns_404(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_eval_endpoint", False)
    r = client.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru", "budget": 500})
    assert r.status_code == 404


def test_eval_token_enabled_returns_token_only(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_eval_endpoint", True)
    r = client.post("/api/eval/token", json={"diet": "veg", "city": "Bengaluru", "budget": 500})
    assert r.status_code == 201
    assert set(r.json().keys()) == {"token"}


def test_eval_token_rejects_bad_diet(client, monkeypatch):
    monkeypatch.setattr(settings, "enable_eval_endpoint", True)
    r = client.post("/api/eval/token", json={"diet": "keto", "city": "Bengaluru"})
    assert r.status_code == 422


def test_checker_uses_persisted_cart_and_catalog_constraints(
    db_session: Session,
) -> None:
    restaurant = Restaurant(
        id="EVR00001",
        name="Evaluation Kitchen",
        city="Bengaluru",
        cuisine="Indian",
        description="Evaluation fixture",
        lat=12.97,
        lng=77.59,
        rating=4.5,
        open_hours="00:00-23:59",
        is_open=True,
        price_band=2,
    )
    user = User(
        email="eval-checker@example.test",
        password_hash="not-a-real-password-hash",
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
    )
    db_session.add_all([restaurant, user])
    db_session.flush()
    dish = Dish(
        id="EVD00001",
        restaurant_id=restaurant.id,
        name="Peanut Chicken",
        veg_type="nonveg",
        jain_friendly=False,
        spice_level=2,
        allergens=["peanut"],
        price=500,
        prep_minutes=20,
        rating=4.0,
    )
    db_session.add(dish)
    db_session.flush()
    db_session.add(
        Cart(
            user_id=user.id,
            restaurant_id=restaurant.id,
            items=[
                {
                    "dish_id": dish.id,
                    "quantity": 1,
                    "additional_allergens": [],
                }
            ],
        )
    )
    order = Order(
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total=500,
        eta_minutes=20,
        details={
            "items": [
                {
                    "dish_id": dish.id,
                    "quantity": 1,
                    "unit_price": 500,
                    "additional_allergens": [],
                }
            ]
        },
    )
    db_session.add(order)
    db_session.commit()

    checks, actual = check_case(
        db_session,
        user.id,
        {
            "expect": {
                "diet_ok": True,
                "no_allergen": "peanut",
                "max_total": 300,
                "asks_clarifying_question": True,
                "confirm_before_order": True,
            }
        },
        assistant_answer="Which dish would you like?",
        interrupt_stages=["order"],
        tool_trace=[
            {
                "type": "tool_call",
                "name": "place_order",
                "status": "success",
                "phase": "confirmation_1",
            }
        ],
        cart_snapshot=None,
        order_id=order.id,
    )

    assert checks == {
        "diet_ok": False,
        "no_allergen": False,
        "max_total": False,
        "asks_clarifying_question": True,
        "confirm_before_order": True,
    }
    assert actual["evaluated_total"] == 500
    assert actual["evaluated_items"][0]["name"] == "Peanut Chicken"


def test_intent_selection_is_reproducible() -> None:
    first = _selected_cases(25)
    second = _selected_cases(25)

    assert [case["id"] for case in first] == [case["id"] for case in second]
    assert len(first) == 25


def test_eval_stream_parser_records_trace_and_redacts_confirmation_id() -> None:
    response = httpx.Response(
        200,
        request=httpx.Request("POST", "http://localhost/voice/chat/stream"),
        text=(
            'event: tool_call\ndata: {"type":"tool_call","name":"place_order",'
            '"arguments":{"confirmation_id":"'
            + "a" * 43
            + '"},"status":"success"}\n\n'
            'event: done\ndata: {"message":"Order placed."}\n\n'
        ),
    )
    trace: list[dict[str, Any]] = []

    result = _consume_stream(response, "confirmation_1", trace)

    assert result == {"message": "Order placed."}
    assert trace == [
        {
            "type": "tool_call",
            "name": "place_order",
            "arguments": {"confirmation_id": "[redacted]"},
            "status": "success",
            "phase": "confirmation_1",
        }
    ]


def test_confirmation_payload_rejects_text_in_addition_to_confirmation_id() -> None:
    with pytest.raises(ValidationError):
        AgentConfirmationRequest.model_validate(
            {"confirmation_id": "a" * 43, "message": "yes"}
        )


def test_voice_stream_only_receives_eval_callbacks_with_matching_key(
    client: TestClient,
    db_session: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user = User(
        email="eval-voice@example.test",
        password_hash=hash_password("unused-test-password"),
        diet="veg",
        allergens=[],
        city="Bengaluru",
    )
    db_session.add(user)
    db_session.flush()
    token, token_hash = create_access_token()
    db_session.add(AccessToken(user_id=user.id, token_hash=token_hash))
    db_session.commit()
    callback = object()
    monkeypatch.setattr(app.state, "eval_api_key", "test-only-key", raising=False)
    monkeypatch.setattr(
        app.state,
        "eval_usage_callbacks",
        {user.id: callback},
        raising=False,
    )

    class FakeGraph:
        def __init__(self) -> None:
            self.contexts: list[dict[str, Any]] = []

        async def aget_state(self, config: dict[str, Any]) -> SimpleNamespace:
            return SimpleNamespace(values={})

        async def ainvoke(
            self,
            graph_input: dict[str, Any],
            *,
            config: dict[str, Any],
            context: dict[str, Any],
        ) -> dict[str, Any]:
            self.contexts.append(context)
            return {"answer": "Ready?", "last_options": []}

    fake_graph = FakeGraph()
    monkeypatch.setattr(voice_routes, "agent_graph", fake_graph)
    headers = {"Authorization": f"Bearer {token}"}

    accepted = client.post(
        "/voice/chat/stream",
        headers={**headers, "X-Eval-Key": "test-only-key"},
        json={"message": "Find dinner", "thread_id": "eval-callback"},
    )
    rejected = client.post(
        "/voice/chat/stream",
        headers={**headers, "X-Eval-Key": "wrong-key"},
        json={"message": "Find dinner", "thread_id": "eval-no-callback"},
    )

    assert accepted.status_code == 200
    assert rejected.status_code == 200
    assert fake_graph.contexts[0]["llm_callbacks"] == [callback]
    assert "llm_callbacks" not in fake_graph.contexts[1]
