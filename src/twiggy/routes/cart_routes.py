from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from twiggy.auth import get_current_user
from twiggy.db import get_db
from twiggy.models import User
from twiggy.schemas import CartAddRequest, CartQuantityRequest
from twiggy.services.cart import (
    add_to_cart,
    remove_from_cart,
    update_cart_item,
    view_cart,
    view_cart_by_id,
)

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("")
def read_cart(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return view_cart(db, current_user.id)


@router.post("/items", status_code=201)
def add_item(
    payload: CartAddRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return add_to_cart(
        db,
        current_user,
        payload.dish_id,
        payload.quantity,
        replace_dish_id=payload.replace_dish_id,
        additional_allergens=payload.additional_allergens,
    )


@router.patch("/items/{dish_id}")
def update_item(
    dish_id: str,
    payload: CartQuantityRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return update_cart_item(db, current_user, dish_id, payload.quantity)


@router.delete("/items/{dish_id}")
def remove_item(
    dish_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return remove_from_cart(db, current_user.id, dish_id)


@router.get("/{cart_id}")
def read_cart(
    cart_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return view_cart_by_id(db, current_user.id, cart_id)