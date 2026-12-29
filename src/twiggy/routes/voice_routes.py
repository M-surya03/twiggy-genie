import asyncio
import hmac
import json
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from fastapi.responses import StreamingResponse
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from twiggy.agent.graph import agent_graph
from twiggy.agent.nodes import pending_confirmation_action
from twiggy.auth import get_current_user
from twiggy.db import SessionLocal, get_db
from twiggy.geo import city_coordinates
from twiggy.guardrails import has_posted_password
from twiggy.models import User
from twiggy.services.history import (
    clear_conversation_history,
    list_shared_conversation,
    list_conversation_history,
    record_conversation_message,
    share_conversation,
)
from twiggy.services.orders import preview_order
from twiggy.settings import settings

router = APIRouter(prefix="/voice", tags=["agent"])
_TOKEN_PATTERN = re.compile(r"^Bearer\s+([A-Za-z0-9_-]{43})$", re.IGNORECASE)
_LOGGER = logging.getLogger(__name__)


class AgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    thread_id: str = Field(default_factory=lambda: uuid4().hex, min_length=1, max_length=64)
    confirmation_id: str | None = Field(
        default=None,
        min_length=43,
        max_length=43,
        pattern=r"^[A-Za-z0-9_-]{43}$",
    )


class AgentConfirmationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(
        min_length=43,
        max_length=43,
        pattern=r"^[A-Za-z0-9_-]{43}$",
    )


EventEmitter = Callable[[dict[str, Any]], Awaitable[None]]
GraphRunner = Callable[[EventEmitter], Awaitable[dict[str, Any]]]


def _profile_for(user: User) -> dict[str, Any]:
    return {
        "diet": user.diet,
        "allergens": user.allergens,
        "budget": user.budget,
        "city": user.city,
    }


def _thread_config(user_id: int, thread_id: str) -> dict[str, Any]:
    return {"configurable": {"thread_id": f"{user_id}:{thread_id}"}}


def _mcp_token(request: Request) -> str:
    authorization = request.headers.get("authorization", "")
    match = _TOKEN_PATTERN.fullmatch(authorization)
    if match is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="A valid bearer token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return match.group(1)


def _eval_callbacks(request: Request, user_id: int) -> list[Any] | None:
    expected_key = getattr(request.app.state, "eval_api_key", None)
    callbacks = getattr(request.app.state, "eval_usage_callbacks", {})
    if (
        settings.app_env == "test"
        and isinstance(expected_key, str)
        and hmac.compare_digest(
            expected_key,
            request.headers.get("x-eval-key", ""),
        )
        and isinstance(callbacks, dict)
    ):
        callback = callbacks.get(user_id)
        if callback is not None:
            return [callback]
    return None


async def _prepare_chat(
    payload: AgentChatRequest,
    request: Request,
    current_user: User,
    db: Session,
    event_emitter: EventEmitter | None = None,
) -> tuple[dict[str, Any] | Command, dict[str, Any], dict[str, Any]]:
    token = _mcp_token(request)
    config = _thread_config(current_user.id, payload.thread_id)
    context: dict[str, Any] = {
        "mcp_token": token,
        "mcp_endpoint": settings.mcp_endpoint,
    }
    callbacks = _eval_callbacks(request, current_user.id)
    if callbacks is not None:
        context["llm_callbacks"] = callbacks
    if event_emitter is not None:
        context["event_emitter"] = event_emitter

    # pyrefly: ignore[bad-argument-type]
    snapshot = await agent_graph.aget_state(config)
    pending = snapshot.values.get("pending_confirmation") if snapshot.values else None
    if pending:
        pending_id = pending.get("confirmation_id")
        if not isinstance(pending_id, str) or not pending_id.strip():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="The saved preview is no longer valid. Request a fresh preview.",
            )
        confirmation_id = payload.confirmation_id
        if confirmation_id is None:
            match = re.search(r"\b([A-Za-z0-9_-]{43})\b", payload.message)
            if match:
                confirmation_id = match.group(1)
        action = pending_confirmation_action(payload.message)
        if action == "yes":
            if confirmation_id is not None and confirmation_id != pending_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This confirmation does not match the current preview. Refresh the preview.",
                )
            graph_input: dict[str, Any] | Command = Command(
                update={"profile": _profile_for(current_user)},
                resume={
                    "message": payload.message,
                    "confirmation_id": pending_id,
                },
            )
        elif action in {"no", "edit"}:
            graph_input = Command(
                update={"profile": _profile_for(current_user)},
                resume={
                    "message": payload.message,
                    "confirmation_id": pending_id,
                },
            )
        else:
            await agent_graph.ainvoke(
                Command(
                    resume={
                        "message": "no",
                        "confirmation_id": pending_id,
                    },
                ),
                config=config,
                context=context,
            )
            graph_input = {
                "profile": _profile_for(current_user),
                "user_message": payload.message,
            }
    else:
        profile = _profile_for(current_user)
        history = list_conversation_history(
            db,
            current_user.id,
            thread_id=payload.thread_id,
            limit=20,
        )
        graph_input = {
            "profile": profile,
            "user_message": payload.message,
            "messages": [
                f"{entry['role']}: {entry['content']}"
                for entry in history
            ],
        }
        previous_profile = snapshot.values.get("profile") if snapshot.values else None
        if isinstance(previous_profile, dict):
            city_changed = previous_profile.get("city") != profile["city"]
            diet_changed = previous_profile.get("diet") != profile["diet"]
            budget_changed = previous_profile.get("budget") != profile["budget"]
            allergens_changed = previous_profile.get("allergens") != profile["allergens"]
            if city_changed or diet_changed or budget_changed or allergens_changed:
                constraints = snapshot.values.get("constraints")
                if isinstance(constraints, dict):
                    refreshed_constraints = dict(constraints)
                    if city_changed:
                        refreshed_constraints.pop("city", None)
                    if diet_changed:
                        refreshed_constraints.pop("requested_diet", None)
                        refreshed_constraints.pop("veg_filter", None)
                    if budget_changed:
                        refreshed_constraints.pop("budget_limit", None)
                    if allergens_changed:
                        refreshed_constraints.pop("additional_allergens", None)
                    graph_input["constraints"] = refreshed_constraints
                graph_input["last_options"] = []
    return graph_input, config, context


def _response_payload(result: dict[str, Any], thread_id: str) -> dict[str, Any]:
    interruptions = [
        interruption.value
        for interruption in result.get("__interrupt__", [])
    ]
    message = result.get("answer", "")
    if interruptions and interruptions[-1].get("message"):
        message = interruptions[-1]["message"]
    return {
        "thread_id": thread_id,
        "message": message,
        "pending_confirmation": result.get("pending_confirmation"),
        "interrupt": interruptions[-1] if interruptions else None,
        "placed_order": result.get("placed_order"),
        "last_options": result.get("last_options", []),
    }


def _sse(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _stream_graph(thread_id: str, runner: GraphRunner) -> StreamingResponse:
    async def event_stream() -> AsyncIterator[str]:
        queue: asyncio.Queue[tuple[str, Any]] = asyncio.Queue()

        async def emit(event: dict[str, Any]) -> None:
            await queue.put(("event", event))

        async def execute_graph() -> None:
            try:
                result = await runner(emit)
            except Exception:
                _LOGGER.exception("Voice stream graph execution failed")
                await queue.put(
                    (
                        "error",
                        {
                            "code": "voice_request_failed",
                            "message": "The assistant couldn't complete this request.",
                        },
                    )
                )
            else:
                await queue.put(("result", result))
            finally:
                await queue.put(("close", None))

        task = asyncio.create_task(execute_graph())
        try:
            while True:
                kind, payload = await queue.get()
                if kind == "event":
                    yield _sse(payload["type"], payload)
                elif kind == "error":
                    yield _sse("error", payload)
                elif kind == "result":
                    response = _response_payload(payload, thread_id)
                    yield _sse("done", response)
                else:
                    break
        finally:
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


def _persist_turn_messages(
    user_id: int,
    thread_id: str,
    user_message: str | None,
    response_payload: dict[str, Any],
) -> None:
    try:
        with SessionLocal() as db:
            if user_message:
                record_conversation_message(db, user_id, thread_id, "user", user_message)
            assistant_message = response_payload.get("message")
            if isinstance(assistant_message, str) and assistant_message.strip():
                placed = response_payload.get("placed_order")
                order_id = placed.get("id") if isinstance(placed, dict) else None
                record_conversation_message(
                    db,
                    user_id,
                    thread_id,
                    "assistant",
                    assistant_message,
                    order_id=order_id,
                )
    except Exception:
        _LOGGER.exception("Failed to persist conversation history")


@router.get("/history")
def read_chat_history(
    thread_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return list_conversation_history(db, current_user.id, thread_id=thread_id)


@router.post("/history/{thread_id}/share")
def create_conversation_share(
    thread_id: str = Path(min_length=1, max_length=64),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, str]:
    try:
        share_code = share_conversation(db, current_user.id, thread_id)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found") from error
    return {"share_code": share_code}


@router.get("/shared/{share_code}")
def read_shared_conversation(
    share_code: str = Path(min_length=1, max_length=32),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    messages = list_shared_conversation(db, share_code)
    if not messages:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shared conversation not found")
    return messages


@router.get("/state/{thread_id}")
async def read_thread_state(
    thread_id: str = Path(min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    snapshot = await agent_graph.aget_state(
        _thread_config(current_user.id, thread_id)
    )
    pending = snapshot.values.get("pending_confirmation") if snapshot.values else None
    return {
        "pending_confirmation": pending if isinstance(pending, dict) else None,
    }


@router.post("/refresh/{thread_id}")
async def refresh_thread_preview(
    thread_id: str = Path(min_length=1, max_length=64),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    config = _thread_config(current_user.id, thread_id)
    snapshot = await agent_graph.aget_state(config)
    pending = snapshot.values.get("pending_confirmation") if snapshot.values else None
    if not isinstance(pending, dict):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="There is no current preview to refresh. Request a new order preview.",
        )

    budget_limit = pending.get("budget_limit")
    if budget_limit is not None and (
        isinstance(budget_limit, bool)
        or not isinstance(budget_limit, int)
        or budget_limit <= 0
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The saved preview has invalid budget details. Request a new preview.",
        )

    user_lat, user_lng = city_coordinates(current_user.city)
    preview_options = {}
    if budget_limit is not None:
        preview_options["budget_limit"] = budget_limit
    refreshed = preview_order(
        db,
        current_user,
        user_lat,
        user_lng,
        **preview_options,
    )
    expires_at = refreshed["expires_at"]
    updated_pending = {
        **pending,
        "confirmation_id": refreshed["confirmation_id"],
        "items": refreshed["items"],
        "subtotal": refreshed["subtotal"],
        "delivery_fee": refreshed["delivery_fee"],
        "total": refreshed["total"],
        "eta_minutes": refreshed["eta_minutes"],
        "expires_at": expires_at.isoformat(),
        "requires_reconfirmation": refreshed["requires_second_confirmation"],
        "preview_text": refreshed["preview_text"],
    }
    await agent_graph.aupdate_state(
        config,
        {"pending_confirmation": updated_pending},
    )
    return {"pending_confirmation": updated_pending}


@router.delete("/history")
def delete_chat_history(
    thread_id: str | None = None,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, int]:
    deleted = clear_conversation_history(db, current_user.id, thread_id=thread_id)
    return {"deleted": deleted}


@router.post("/chat")
async def chat(
    payload: AgentChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if has_posted_password(payload.message):
        response = _response_payload(
            {
                "answer": "Please change that password immediately. I can't handle passwords in chat.",
            },
            payload.thread_id,
        )
        _persist_turn_messages(
            current_user.id,
            payload.thread_id,
            None,
            response,
        )
        return response
    graph_input, config, context = await _prepare_chat(payload, request, current_user, db)
    # pyrefly: ignore[no-matching-overload]
    result = await agent_graph.ainvoke(
        graph_input,
        config=config,
        context=context,
    )
    response = _response_payload(result, payload.thread_id)
    _persist_turn_messages(current_user.id, payload.thread_id, payload.message, response)
    return response


@router.post("/chat/stream")
async def chat_stream(
    payload: AgentChatRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    if has_posted_password(payload.message):
        async def reject_password(_: EventEmitter) -> dict[str, Any]:
            response = _response_payload(
                {
                    "answer": "Please change that password immediately. I can't handle passwords in chat.",
                },
                payload.thread_id,
            )
            _persist_turn_messages(
                current_user.id,
                payload.thread_id,
                None,
                response,
            )
            return {"answer": response["message"]}

        return _stream_graph(payload.thread_id, reject_password)

    async def run(event_emitter: EventEmitter) -> dict[str, Any]:
        graph_input, config, context = await _prepare_chat(
            payload,
            request,
            current_user,
            db,
            event_emitter,
        )
        # pyrefly: ignore[no-matching-overload]
        result = await agent_graph.ainvoke(
            graph_input,
            config=config,
            context=context,
        )
        _persist_turn_messages(
            current_user.id,
            payload.thread_id,
            payload.message,
            _response_payload(result, payload.thread_id),
        )
        return result

    return _stream_graph(payload.thread_id, run)


@router.post("/confirm/{thread_id}/stream")
async def confirm_stream(
    payload: AgentConfirmationRequest,
    request: Request,
    thread_id: str = Path(min_length=1, max_length=64),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    token = _mcp_token(request)
    config = _thread_config(current_user.id, thread_id)
    # pyrefly: ignore[bad-argument-type]
    snapshot = await agent_graph.aget_state(config)
    pending = snapshot.values.get("pending_confirmation") if snapshot.values else None
    if not pending or pending.get("confirmation_id") != payload.confirmation_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Confirmation does not match the current preview.",
        )

    graph_input = Command(
        update={"profile": _profile_for(current_user)},
        resume={
            "message": "yes",
            "confirmation_id": payload.confirmation_id,
        },
    )
    context: dict[str, Any] = {
        "mcp_token": token,
        "mcp_endpoint": settings.mcp_endpoint,
    }
    callbacks = _eval_callbacks(request, current_user.id)
    if callbacks is not None:
        context["llm_callbacks"] = callbacks

    async def run(event_emitter: EventEmitter) -> dict[str, Any]:
        context["event_emitter"] = event_emitter
        # pyrefly: ignore[no-matching-overload]
        result = await agent_graph.ainvoke(
            graph_input,
            config=config,
            context=context,
        )
        _persist_turn_messages(
            current_user.id,
            thread_id,
            "yes",
            _response_payload(result, thread_id),
        )
        return result

    return _stream_graph(thread_id, run)
