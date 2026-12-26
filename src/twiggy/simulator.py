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


def advance_orders(db: Session, now: datetime | None = None) -> int:
    current_time = now or datetime.now(timezone.utc)
    interval = timedelta(seconds=_ORDER_STATUS_INTERVAL_SECONDS)
    advanced = 0

    with db.begin_nested():
        user_ids = db.scalars(select(User.id)).all()
        for user_id in user_ids:
            orders = db.scalars(
                select(Order)
                .where(
                    Order.user_id == user_id,
                    Order.status.in_(_STATUS_TRANSITIONS),
                    Order.next_transition_at <= current_time,
                )
                .with_for_update(skip_locked=True)
            ).all()
            for order in orders:
                next_status = _STATUS_TRANSITIONS[order.status]
                order.status = next_status
                order.next_transition_at = (
                    None
                    if next_status == "DELIVERED"
                    else current_time + interval
                )
                db.add(
                    OrderEvent(
                        user_id=user_id,
                        order_id=order.id,
                        status=next_status,
                        created_at=current_time,
                    )
                )
                advanced += 1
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