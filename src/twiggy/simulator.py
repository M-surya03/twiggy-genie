import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from twiggy.app_config import positive_int
from twiggy.db import SessionLocal
from twiggy.models import Order, OrderEvent, User

_STATUS_TRANSITIONS = {
    "PLACED": "ACCEPTED",
    "ACCEPTED": "PREPARING",
    "PREPARING": "OUT_FOR_DELIVERY",
    "OUT_FOR_DELIVERY": "DELIVERED",
}
_ORDER_STATUS_INTERVAL_SECONDS = positive_int("order_status_interval_seconds")


def _utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def advance_orders(
    db: Session,
    now: datetime | None = None,
    *,
    user_id: int | None = None,
    order_id: int | None = None,
) -> int:
    current_time = _utc(now or datetime.now(timezone.utc))
    interval = timedelta(seconds=_ORDER_STATUS_INTERVAL_SECONDS)
    advanced = 0

    with db.begin_nested():
        user_ids = (
            [user_id]
            if user_id is not None
            else db.scalars(select(User.id)).all()
        )
        for owner_id in user_ids:
            statement = (
                select(Order)
                .where(
                    Order.user_id == owner_id,
                    Order.status.in_(_STATUS_TRANSITIONS),
                    Order.next_transition_at <= current_time,
                )
                .with_for_update(skip_locked=True)
            )
            if order_id is not None:
                statement = statement.where(Order.id == order_id)
            orders = db.scalars(statement).all()
            for order in orders:
                transition_at = order.next_transition_at
                if transition_at is None:
                    continue
                transition_at = _utc(transition_at)
                while (
                    order.status in _STATUS_TRANSITIONS
                    and transition_at <= current_time
                ):
                    next_status = _STATUS_TRANSITIONS[order.status]
                    order.status = next_status
                    order.next_transition_at = (
                        None
                        if next_status == "DELIVERED"
                        else transition_at + interval
                    )
                    db.add(
                        OrderEvent(
                            user_id=owner_id,
                            order_id=order.id,
                            status=next_status,
                            created_at=transition_at,
                        )
                    )
                    advanced += 1
                    if order.next_transition_at is None:
                        break
                    transition_at += interval
        db.flush()
    db.commit()
    return advanced


def _advance_persisted_orders() -> int:
    with SessionLocal() as db:
        return advance_orders(db)


async def run_order_simulator() -> None:
    while True:
        await asyncio.sleep(_ORDER_STATUS_INTERVAL_SECONDS)
        await asyncio.to_thread(_advance_persisted_orders)