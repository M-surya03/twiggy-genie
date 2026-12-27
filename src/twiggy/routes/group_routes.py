from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from twiggy.auth import get_current_user
from twiggy.db import get_db
from twiggy.models import User
from twiggy.services.groups import (
    _group_payload,
    add_group_item_by_share_code,
    create_group_order,
    get_group_by_share_code,
    get_user_group,
    sync_group_to_cart,
)

router = APIRouter(prefix="/groups", tags=["groups"])


class CreateGroupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    city: str | None = Field(default=None, max_length=80)


class AddGroupItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(min_length=1, max_length=8)
    added_by: str = Field(min_length=1, max_length=80)
    quantity: int = Field(default=1, ge=1, le=50)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_group(
    payload: CreateGroupRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return create_group_order(db, current_user, payload.name, city=payload.city)


@router.get("/shared/{share_code}")
def read_shared_group(
    share_code: str,
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return get_group_by_share_code(db, share_code)


@router.post("/shared/{share_code}/items")
def add_shared_group_item(
    share_code: str,
    payload: AddGroupItemRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return add_group_item_by_share_code(
        db,
        share_code,
        current_user,
        dish_id=payload.dish_id,
        added_by=payload.added_by,
        quantity=payload.quantity,
    )


@router.get("/{group_id}")
def read_group(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    group = get_user_group(db, current_user.id, group_id)
    if group is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Group not found")
    return _group_payload(db, group)


@router.post("/{group_id}/sync-cart")
def sync_group_cart(
    group_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return sync_group_to_cart(db, current_user, group_id)
