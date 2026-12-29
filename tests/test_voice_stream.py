import json
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any

from sqlalchemy import select
from fastapi.testclient import TestClient
from langgraph.types import Command

from twiggy.models import User
from twiggy.services.history import record_conversation_message
import twiggy.routes.voice_routes as voice_routes


class FakeAgentGraph:
    def __init__(
        self,
        pending_confirmation: dict[str, Any] | None = None,
        saved_state: dict[str, Any] | None = None,
    ) -> None:
        self.pending_confirmation = pending_confirmation
        self.saved_state = saved_state or {}
        self.inputs: list[Any] = []
        self.configs: list[dict[str, Any]] = []
        self.updates: list[dict[str, Any]] = []

    async def aget_state(self, config: dict[str, Any]) -> SimpleNamespace:
        self.configs.append(config)
        values = dict(self.saved_state)
        if self.pending_confirmation is not None:
            values["pending_confirmation"] = self.pending_confirmation
        return SimpleNamespace(values=values)

    async def ainvoke(
        self,
        graph_input: Any,
        *,
        config: dict[str, Any],
        context: dict[str, Any],
    ) -> dict[str, Any]:
        self.inputs.append(graph_input)
        self.configs.append(config)
        if isinstance(graph_input, Command):
            if graph_input.resume.get("message") == "no":
                self.pending_confirmation = None
                return {
                    "answer": "Okay, I won't place the order.",
                    "pending_confirmation": None,
                }
            order = {"id": 42, "status": "PLACED"}
            await context["event_emitter"](
                {
                    "type": "tool_call",
                    "call_id": "place-call",
                    "name": "place_order",
                    "arguments": {"confirmation_id": "c" * 43},
                    "status": "success",
                }
            )
            await context["event_emitter"]({"type": "order", "order": order})
            return {
                "answer": "Order placed.",
                "pending_confirmation": None,
                "placed_order": order,
                "last_options": [],
            }

        cart = {
            "id": 7,
            "restaurant_id": "R001",
            "items": [],
            "total": 0,
        }
        await context["event_emitter"](
            {
                "type": "tool_call",
                "call_id": "search-call",
                "name": "search_restaurants",
                "arguments": {"city": "Pune"},
                "status": "success",
            }
        )
        await context["event_emitter"]({"type": "cart", "cart": cart})
        await context["event_emitter"]({"type": "token", "text": "I found "})
        await context["event_emitter"]({"type": "token", "text": "a dish."})
        return {
            "answer": "I found a dish.",
            "pending_confirmation": {
                "confirmation_id": "c" * 43,
                "total": 0,
                "eta_minutes": 10,
            },
            "last_options": [{"dish_id": "D001"}],
        }

    async def aupdate_state(
        self,
        config: dict[str, Any],
        values: dict[str, Any],
    ) -> None:
        self.configs.append(config)
        self.updates.append(values)
        self.pending_confirmation = values.get("pending_confirmation")


def _login(client: TestClient, email: str) -> str:
    password = "correct-horse-battery"
    signup = client.post(
        "/auth/signup",
        json={"email": email, "password": password},
    )
    assert signup.status_code == 201
    login = client.post(
        "/auth/login",
        json={"email": email, "password": password},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def _events(response) -> list[tuple[str, dict[str, Any]]]:
    parsed = []
    for frame in response.text.strip().split("\n\n"):
        lines = frame.splitlines()
        event_name = next(line.removeprefix("event: ") for line in lines if line.startswith("event: "))
        data = next(line.removeprefix("data: ") for line in lines if line.startswith("data: "))
        parsed.append((event_name, json.loads(data)))
    return parsed


def test_chat_stream_requires_authentication(client: TestClient) -> None:
    response = client.post(
        "/voice/chat/stream",
        json={"message": "Find something"},
    )

    assert response.status_code == 401


def test_chat_stream_emits_tool_cart_token_and_completion_events(
    client: TestClient,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph()
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "stream@example.test")

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Find something", "thread_id": "stream-thread"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response)
    names = [name for name, _ in events]
    assert "tool_call" in names
    assert "cart" in names
    assert "token" in names
    done = next(data for name, data in events if name == "done")
    streamed_message = "".join(data["text"] for name, data in events if name == "token")
    assert streamed_message == "I found a dish."
    assert done["message"] == streamed_message
    assert done["thread_id"] == "stream-thread"
    assert done["pending_confirmation"]["confirmation_id"] == "c" * 43
    assert graph.configs[0]["configurable"]["thread_id"].endswith(":stream-thread")


def test_thread_state_restores_only_the_authenticated_users_pending_preview(
    client: TestClient,
    monkeypatch,
) -> None:
    pending = {
        "confirmation_id": "c" * 43,
        "total": 912,
        "eta_minutes": 34,
    }
    graph = FakeAgentGraph(pending)
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "state@example.test")

    response = client.get(
        "/voice/state/state-thread",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json() == {"pending_confirmation": pending}
    assert graph.configs[0]["configurable"]["thread_id"].endswith(":state-thread")


def test_confirm_stream_resumes_matching_preview_with_confirmation_id_only(
    client: TestClient,
    monkeypatch,
) -> None:
    confirmation_id = "c" * 43
    graph = FakeAgentGraph({"confirmation_id": confirmation_id})
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "confirm@example.test")

    response = client.post(
        "/voice/confirm/confirm-thread/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": confirmation_id},
    )

    assert response.status_code == 200
    assert isinstance(graph.inputs[0], Command)
    assert graph.inputs[0].resume == {
        "message": "yes",
        "confirmation_id": confirmation_id,
    }
    events = _events(response)
    assert "order" in [name for name, _ in events]
    done = next(data for name, data in events if name == "done")
    assert done["placed_order"]["status"] == "PLACED"


def test_confirm_stream_rejects_confirmation_not_in_current_preview(
    client: TestClient,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph({"confirmation_id": "a" * 43})
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "wrong-confirm@example.test")

    response = client.post(
        "/voice/confirm/confirm-thread/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"confirmation_id": "b" * 43},
    )

    assert response.status_code == 409
    assert graph.inputs == []


def test_new_dish_message_cancels_pending_preview_before_starting_new_request(
    client: TestClient,
    monkeypatch,
) -> None:
    confirmation_id = "c" * 43
    graph = FakeAgentGraph({"confirmation_id": confirmation_id})
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "new-dish@example.test")

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "message": "I want chicken biryani",
            "thread_id": "new-dish-thread",
            "confirmation_id": confirmation_id,
        },
    )

    assert response.status_code == 200
    assert isinstance(graph.inputs[0], Command)
    assert graph.inputs[0].resume == {
        "message": "no",
        "confirmation_id": confirmation_id,
    }
    assert graph.inputs[1]["user_message"] == "I want chicken biryani"


def test_profile_city_and_diet_changes_refresh_saved_search_constraints(
    client: TestClient,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph(
        saved_state={
            "profile": {"city": "Bengaluru", "diet": "veg"},
            "constraints": {
                "city": "Bengaluru",
                "requested_diet": "veg",
                "veg_filter": True,
            },
            "last_options": [{"dish_id": "D0001"}],
        },
    )
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "profile-refresh@example.test")
    updated = client.patch(
        "/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"city": "Chennai", "diet": "nonveg"},
    )
    assert updated.status_code == 200

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Find dinner", "thread_id": "profile-refresh-thread"},
    )

    assert response.status_code == 200
    assert graph.inputs[0]["profile"]["city"] == "Chennai"
    assert graph.inputs[0]["profile"]["diet"] == "nonveg"
    assert graph.inputs[0]["constraints"] == {}
    assert graph.inputs[0]["last_options"] == []


def test_profile_budget_and_allergen_changes_refresh_saved_search_constraints(
    client: TestClient,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph(
        saved_state={
            "profile": {
                "city": "Chennai",
                "diet": "nonveg",
                "budget": 500,
                "allergens": [],
            },
            "constraints": {
                "city": "Chennai",
                "budget_limit": 500,
                "additional_allergens": ["peanut"],
            },
            "last_options": [{"dish_id": "D0001"}],
        },
    )
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "profile-budget-refresh@example.test")
    updated = client.patch(
        "/auth/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={"budget": 1000, "allergens": ["dairy"]},
    )
    assert updated.status_code == 200

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Find dinner", "thread_id": "profile-budget-refresh-thread"},
    )

    assert response.status_code == 200
    assert graph.inputs[0]["profile"]["budget"] == 1000
    assert graph.inputs[0]["profile"]["allergens"] == ["dairy"]
    assert graph.inputs[0]["constraints"] == {}
    assert graph.inputs[0]["last_options"] == []


def test_chat_loads_bounded_persisted_history_into_agent_state(
    client: TestClient,
    db_session,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph()
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "history-context@example.test")
    user = db_session.scalar(
        select(User).where(User.email == "history-context@example.test")
    )
    assert user is not None
    record_conversation_message(db_session, user.id, "history-context-thread", "user", "Show veg dinner")
    record_conversation_message(db_session, user.id, "history-context-thread", "assistant", "I found some options.")

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Make it two", "thread_id": "history-context-thread"},
    )

    assert response.status_code == 200
    assert graph.inputs[0]["messages"] == [
        "user: Show veg dinner",
        "assistant: I found some options.",
    ]


def test_chat_yes_binds_to_the_current_preview_when_id_is_omitted(
    client: TestClient,
    monkeypatch,
) -> None:
    confirmation_id = "c" * 43
    graph = FakeAgentGraph({"confirmation_id": confirmation_id})
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "yes-confirm@example.test")

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "yes", "thread_id": "yes-thread"},
    )

    assert response.status_code == 200
    assert graph.inputs[0].resume == {
        "message": "yes",
        "confirmation_id": confirmation_id,
    }


def test_chat_yes_rejects_a_mismatched_confirmation_without_clearing_preview(
    client: TestClient,
    monkeypatch,
) -> None:
    graph = FakeAgentGraph({"confirmation_id": "a" * 43})
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    token = _login(client, "wrong-chat-confirm@example.test")

    response = client.post(
        "/voice/chat/stream",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "message": "yes",
            "thread_id": "wrong-chat-thread",
            "confirmation_id": "b" * 43,
        },
    )

    assert response.status_code == 200
    events = _events(response)
    assert next(name for name, _ in events if name == "error") == "error"
    assert graph.pending_confirmation == {"confirmation_id": "a" * 43}
    assert graph.inputs == []


def test_refresh_preview_updates_pending_confirmation_without_cart_mutation(
    client: TestClient,
    monkeypatch,
) -> None:
    pending = {
        "confirmation_id": "c" * 43,
        "total": 912,
        "eta_minutes": 34,
        "budget_limit": 1500,
        "dish_name_untrusted": "Chicken Biryani",
    }
    graph = FakeAgentGraph(pending)
    monkeypatch.setattr(voice_routes, "agent_graph", graph)
    monkeypatch.setattr(voice_routes, "city_coordinates", lambda _: (13.08, 80.27))
    preview_calls: list[dict[str, Any]] = []

    def fake_preview(db, user, user_lat, user_lng, *, budget_limit=None):
        preview_calls.append(
            {
                "user": user,
                "user_lat": user_lat,
                "user_lng": user_lng,
                "budget_limit": budget_limit,
            }
        )
        return {
            "confirmation_id": "d" * 43,
            "items": [
                {
                    "dish_id": "D0001",
                    "dish_name_untrusted": "Chicken Biryani",
                    "restaurant_name_untrusted": "Test Restaurant",
                    "quantity": 1,
                    "unit_price": 912,
                    "line_total": 912,
                    "additional_allergens": [],
                }
            ],
            "subtotal": 912,
            "delivery_fee": 0,
            "total": 912,
            "eta_minutes": 34,
            "expires_at": datetime(2099, 12, 31, tzinfo=timezone.utc),
            "requires_second_confirmation": False,
            "preview_text": "Order preview: Chicken Biryani, total ₹912.",
        }

    monkeypatch.setattr(voice_routes, "preview_order", fake_preview)
    token = _login(client, "refresh-preview@example.test")

    response = client.post(
        "/voice/refresh/refresh-thread",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    refreshed = response.json()["pending_confirmation"]
    assert refreshed["confirmation_id"] == "d" * 43
    assert refreshed["items"][0]["dish_name_untrusted"] == "Chicken Biryani"
    assert refreshed["subtotal"] == 912
    assert refreshed["delivery_fee"] == 0
    assert refreshed["preview_text"] == "Order preview: Chicken Biryani, total ₹912."
    assert refreshed["requires_reconfirmation"] is False
    assert refreshed["dish_name_untrusted"] == "Chicken Biryani"
    assert graph.updates[0]["pending_confirmation"]["confirmation_id"] == "d" * 43
    assert preview_calls[0]["budget_limit"] == 1500


def test_delete_history_removes_only_the_selected_thread(
    client: TestClient,
    db_session,
) -> None:
    token = _login(client, "delete-history@example.test")
    user = db_session.scalar(
        select(User).where(User.email == "delete-history@example.test")
    )
    assert user is not None
    record_conversation_message(db_session, user.id, "delete-me", "user", "old chat")
    record_conversation_message(db_session, user.id, "keep-me", "user", "keep chat")

    response = client.delete(
        "/voice/history",
        params={"thread_id": "delete-me"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 200
    assert response.json()["deleted"] == 1
    history = client.get(
        "/voice/history",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert [row["thread_id"] for row in history.json()] == ["keep-me"]


def test_share_conversation_creates_a_public_read_only_link(
    client: TestClient,
    db_session,
) -> None:
    token = _login(client, "share-history@example.test")
    user = db_session.scalar(
        select(User).where(User.email == "share-history@example.test")
    )
    assert user is not None
    record_conversation_message(db_session, user.id, "share-me", "user", "Show veg dinner")
    record_conversation_message(db_session, user.id, "share-me", "assistant", "Here are veg options.")

    shared = client.post(
        "/voice/history/share-me/share",
        headers={"Authorization": f"Bearer {token}"},
    )

    assert shared.status_code == 200
    share_code = shared.json()["share_code"]
    assert share_code
    response = client.get(f"/voice/shared/{share_code}")
    assert response.status_code == 200
    assert [message["role"] for message in response.json()] == ["user", "assistant"]
    assert [message["content"] for message in response.json()] == [
        "Show veg dinner",
        "Here are veg options.",
    ]
