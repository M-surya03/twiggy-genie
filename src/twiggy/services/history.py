import secrets
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from twiggy.models import ConversationMessage, Order, OrderItem, Restaurant
from twiggy.simulator import advance_orders


def list_order_history(
    db: Session,
    user_id: int,
    *,
    limit: int = 25,
) -> list[dict[str, Any]]:
    """Return persisted order history with normalized order_items for a user."""
    advance_orders(db, user_id=user_id)
    orders = db.scalars(
        select(Order)
        .where(Order.user_id == user_id)
        .order_by(Order.id.desc())
        .limit(limit)
    ).all()
    if not orders:
        return []

    order_ids = [order.id for order in orders]
    items_rows = db.scalars(
        select(OrderItem)
        .where(OrderItem.order_id.in_(order_ids), OrderItem.user_id == user_id)
        .order_by(OrderItem.id)
    ).all()
    items_by_order: dict[int, list[dict[str, Any]]] = {}
    created_by_order: dict[int, str] = {}
    for row in items_rows:
        created_by_order.setdefault(row.order_id, row.created_at.isoformat())
        items_by_order.setdefault(row.order_id, []).append(
            {
                "id": row.id,
                "dish_id": row.dish_id,
                "dish_name": row.dish_name,
                "restaurant_id": row.restaurant_id,
                "restaurant_name": row.restaurant_name,
                "quantity": row.quantity,
                "unit_price": row.unit_price,
                "line_total": row.line_total,
            }
        )

    restaurant_ids = {order.restaurant_id for order in orders if order.restaurant_id}
    restaurant_names: dict[str, str] = {}
    if restaurant_ids:
        for rest in db.scalars(select(Restaurant).where(Restaurant.id.in_(restaurant_ids))).all():
            restaurant_names[rest.id] = rest.name

    history = []
    for order in orders:
        items = items_by_order.get(order.id, [])
        rest_name = (
            items[0]["restaurant_name"]
            if items
            else restaurant_names.get(order.restaurant_id or "", "")
        )
        history.append(
            {
                "id": order.id,
                "status": order.status,
                "total": order.total,
                "eta_minutes": order.eta_minutes,
                "restaurant_id": order.restaurant_id,
                "restaurant_name": rest_name,
                "delivery_address": order.delivery_address or (order.details or {}).get("delivery_address"),
                "created_at": created_by_order.get(order.id),
                "items": items,
            }
        )
    return history


def record_conversation_message(
    db: Session,
    user_id: int,
    thread_id: str,
    role: str,
    content: str,
    *,
    order_id: int | None = None,
) -> ConversationMessage:
    entry = ConversationMessage(
        user_id=user_id,
        thread_id=thread_id[:64],
        role=role[:24],
        content=content[:4000],
        order_id=order_id,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def list_conversation_history(
    db: Session,
    user_id: int,
    *,
    thread_id: str | None = None,
    limit: int = 50,
) -> list[dict[str, Any]]:
    statement = select(ConversationMessage).where(ConversationMessage.user_id == user_id)
    if thread_id:
        statement = statement.where(ConversationMessage.thread_id == thread_id)
    rows = db.scalars(
        statement.order_by(ConversationMessage.id.desc()).limit(limit)
    ).all()
    rows.reverse()
    return [
        {
            "id": row.id,
            "thread_id": row.thread_id,
            "role": row.role,
            "content": row.content,
            "order_id": row.order_id,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]


def clear_conversation_history(
    db: Session,
    user_id: int,
    *,
    thread_id: str | None = None,
) -> int:
    statement = delete(ConversationMessage).where(ConversationMessage.user_id == user_id)
    if thread_id:
        statement = statement.where(ConversationMessage.thread_id == thread_id)
    result = db.execute(statement)
    db.commit()
    return int(result.rowcount or 0)


def share_conversation(
    db: Session,
    user_id: int,
    thread_id: str,
) -> str:
    rows = db.scalars(
        select(ConversationMessage)
        .where(
            ConversationMessage.user_id == user_id,
            ConversationMessage.thread_id == thread_id,
        )
        .order_by(ConversationMessage.id)
    ).all()
    if not rows:
        raise ValueError("conversation_not_found")

    share_code = next(
        (row.share_code for row in rows if row.share_code),
        secrets.token_urlsafe(16),
    )
    for row in rows:
        row.share_code = share_code
    db.commit()
    return share_code


def list_shared_conversation(
    db: Session,
    share_code: str,
) -> list[dict[str, Any]]:
    rows = db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.share_code == share_code)
        .order_by(ConversationMessage.id)
    ).all()
    return [
        {
            "id": row.id,
            "role": row.role,
            "content": row.content,
            "order_id": row.order_id,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
