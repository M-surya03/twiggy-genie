import asyncio
import json
import re
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from twiggy.app_config import positive_int
from twiggy.auth import get_current_user
from twiggy.db import SessionLocal, get_db
from twiggy.models import User
from twiggy.schemas import PlaceOrderRequest, PreviewOrderRequest
from twiggy.services.errors import ServiceError
from twiggy.services.history import list_order_history
from twiggy.services.orders import (
    cancel_order,
    get_order_view,
    get_user_confirmation,
    list_order_events,
    list_user_orders,
    place_order,
    preview_order,
    reorder_order,
)

router = APIRouter(prefix="/orders", tags=["orders"])
_ORDER_EVENT_POLL_INTERVAL_SECONDS = positive_int(
    "order_event_poll_interval_seconds"
)
_TERMINAL_ORDER_STATUSES = {"CANCELLED", "DELIVERED"}
_EVENT_ID_PATTERN = re.compile(r"^[0-9]+$")


def _event_batch(user_id: int, order_id: int, after_event_id: int) -> dict[str, Any]:
    with SessionLocal() as db:
        return list_order_events(
            db,
            user_id,
            order_id,
            after_event_id=after_event_id,
        )


def _order_event_sse(event: dict[str, Any]) -> str:
    event_id = event["id"]
    data = {
        "order_id": event["order_id"],
        "status": event["status"],
        "created_at": event["created_at"],
    }
    return (
        f"id: {event_id}\n"
        "event: order_status\n"
        f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    )


@router.get("")
def read_orders(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return list_user_orders(db, current_user.id)


@router.get("/history")
def read_order_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return list_order_history(db, current_user.id)


@router.post("/preview")
def preview(
    payload: PreviewOrderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return preview_order(
        db,
        current_user,
        payload.user_lat,
        payload.user_lng,
        budget_limit=payload.budget_limit,
    )


@router.post("/place", status_code=201)
def place(
    payload: PlaceOrderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return place_order(
        db,
        current_user,
        payload.confirmation_id,
        confirm_high_value=payload.confirm_high_value,
    )


@router.post("/{order_id}/cancel")
def cancel(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return cancel_order(db, current_user.id, order_id)


@router.post("/{order_id}/reorder", status_code=201)
def reorder(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return reorder_order(db, current_user, order_id)


@router.get("/{order_id}/confirmation")
def read_confirmation(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    confirmation = get_user_confirmation(db, current_user.id, order_id)
    return {
        "id": confirmation.legacy_confirmation_id or confirmation.id,
        "order_id": confirmation.order_id,
        "confirmed": confirmation.used_at is not None,
    }


@router.get("/{order_id}/events")
def stream_order_events(
    order_id: int,
    last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    if last_event_id is None:
        cursor = 0
    elif _EVENT_ID_PATTERN.fullmatch(last_event_id.strip()):
        cursor = int(last_event_id)
    else:
        raise HTTPException(
            status_code=400,
            detail="Last-Event-ID must be a non-negative integer.",
        )

    initial_batch = list_order_events(
        db,
        current_user.id,
        order_id,
        after_event_id=cursor,
    )
    db.close()

    async def event_stream() -> AsyncIterator[str]:
        batch = initial_batch
        event_cursor = cursor
        while True:
            for event in batch["events"]:
                event_cursor = event["id"]
                yield _order_event_sse(event)
            if batch["status"] in _TERMINAL_ORDER_STATUSES:
                return

            await asyncio.sleep(_ORDER_EVENT_POLL_INTERVAL_SECONDS)
            try:
                batch = await asyncio.to_thread(
                    _event_batch,
                    current_user.id,
                    order_id,
                    event_cursor,
                )
            except ServiceError as error:
                yield (
                    "event: error\n"
                    f"data: {json.dumps({'code': error.code, 'message': error.message})}\n\n"
                )
                return
            if not batch["events"]:
                yield ": keep-alive\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{order_id}")
def read_order(
    order_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return get_order_view(db, current_user.id, order_id)