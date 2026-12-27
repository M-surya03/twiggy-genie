import json
from types import SimpleNamespace
from typing import Any

from fastapi.testclient import TestClient
from langgraph.types import Command

import twiggy.routes.voice_routes as voice_routes


class FakeAgentGraph:
    def __init__(self, pending_confirmation: dict[str, Any] | None = None) -> None:
        self.pending_confirmation = pending_confirmation
        self.inputs: list[Any] = []
        self.configs: list[dict[str, Any]] = []

    async def aget_state(self, config: dict[str, Any]) -> SimpleNamespace:
        self.configs.append(config)
        values = (
            {"pending_confirmation": self.pending_confirmation}
            if self.pending_confirmation is not None
            else {}
        )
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
