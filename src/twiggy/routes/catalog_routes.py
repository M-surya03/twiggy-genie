from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from twiggy.auth import get_current_user
from twiggy.db import get_db
from twiggy.models import User
from twiggy.services.catalog import get_menu, search_catalog
from twiggy.services.suggestions import contextual_suggestions

router = APIRouter(prefix="/catalog", tags=["catalog"])


@router.get("/search")
def search(
    query: str | None = Query(default=None, max_length=120),
    city: str | None = Query(default=None, max_length=80),
    cuisine: str | None = Query(default=None, max_length=80),
    restaurant_id: str | None = Query(default=None, max_length=8),
    veg: bool | None = None,
    min_price: int | None = Query(default=None, ge=0),
    max_price: int | None = Query(default=None, ge=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=0),
    min_spice_level: int | None = Query(default=None, ge=1, le=5),
    max_spice_level: int | None = Query(default=None, ge=1, le=5),
    additional_allergens: list[str] | None = Query(default=None),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[dict[str, Any]]:
    return search_catalog(
        db,
        current_user,
        query=query,
        city=city,
        cuisine=cuisine,
        restaurant_id=restaurant_id,
        veg=veg,
        min_price=min_price,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice_level=min_spice_level,
        max_spice_level=max_spice_level,
        additional_allergens=additional_allergens,
        user_lat=user_lat,
        user_lng=user_lng,
    )


@router.get("/restaurants/{restaurant_id}/menu")
def menu(
    restaurant_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return get_menu(db, restaurant_id, current_user)


@router.get("/suggestions")
def suggestions(
    city: str | None = Query(default=None, max_length=80),
    weather: str | None = Query(default=None, max_length=20),
    hour: int | None = Query(default=None, ge=0, le=23),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict[str, Any]:
    return contextual_suggestions(
        db,
        current_user,
        city=city,
        weather_override=weather,
        hour=hour,
    )