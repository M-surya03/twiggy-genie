from difflib import SequenceMatcher
import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from twiggy.guardrails import (
    DATASET_ALLERGENS,
    allergen_check,
    apply_catalog_guardrails,
    diet_check,
    eta_minutes,
    eta_minutes_expression,
    restaurant_open_check,
)
from twiggy.models import Dish, DishAllergen, Restaurant
from twiggy.services.errors import ServiceError


def _restaurant_data(restaurant: Restaurant) -> dict[str, Any]:
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "description": restaurant.description,
        "lat": restaurant.lat,
        "lng": restaurant.lng,
        "rating": restaurant.rating,
        "is_open": restaurant.is_open,
        "price_band": restaurant.price_band,
    }


def _dish_data(dish: Dish) -> dict[str, Any]:
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "jain_friendly": dish.jain_friendly,
        "spice_level": dish.spice_level,
        "allergens": dish.allergens,
        "price": dish.price,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
    }


def _phonetic_normalize(token: str) -> str:
    """Collapse common transliteration variants (e.g., biriyani -> biryani)."""
    normalized = token.casefold()
    for pattern, replacement in (
        ("iy", "y"),
        ("ee", "i"),
        ("oo", "u"),
        ("aa", "a"),
        ("ph", "f"),
    ):
        normalized = normalized.replace(pattern, replacement)
    return normalized


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _token_match_score(query_token: str, candidate_tokens: list[str], candidate_text: str) -> float:
    """Return a match score in [0.0, 1.0] for one query token against a candidate."""
    if query_token in candidate_tokens:
        return 1.0
    if len(query_token) >= 4 and query_token in candidate_text:
        return 0.95
    norm_q = _phonetic_normalize(query_token)
    best = 0.0
    for cand in candidate_tokens:
        norm_c = _phonetic_normalize(cand)
        if norm_q == norm_c:
            return 0.95
        if len(norm_q) >= 4 and (norm_q in norm_c or norm_c in norm_q):
            best = max(best, 0.9)
            continue
        ratio = SequenceMatcher(None, norm_q, norm_c).ratio()
        if ratio >= 0.78:
            best = max(best, ratio)
    return best


def _query_match_score(query: str, dish_name: str, restaurant_name: str) -> float:
    """Score how well a dish/restaurant pair matches a free-text query."""
    normalized_query = query.strip().casefold()
    dish_lower = dish_name.casefold()
    restaurant_lower = restaurant_name.casefold()
    if normalized_query in dish_lower or normalized_query in restaurant_lower:
        return 3.0

    query_tokens = _tokenize(normalized_query)
    if not query_tokens:
        return 1.0

    combined_text = f"{dish_lower} {restaurant_lower}"
    candidate_tokens = _tokenize(combined_text)
    scores = [
        _token_match_score(token, candidate_tokens, combined_text)
        for token in query_tokens
    ]
    if all(score > 0.0 for score in scores):
        return 1.0 + (sum(scores) / len(scores))
    return 0.0


def search_catalog(
    db: Session,
    profile: object,
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    restaurant_id: str | None = None,
    veg: bool | None = None,
    min_price: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice_level: int | None = None,
    max_spice_level: int | None = None,
    additional_allergens: list[str] | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
) -> list[dict[str, Any]]:
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ServiceError("invalid_price_range", "Minimum price exceeds maximum price.", 422)
    if (
        min_spice_level is not None
        and max_spice_level is not None
        and min_spice_level > max_spice_level
    ):
        raise ServiceError(
            "invalid_spice_range",
            "Minimum spice level exceeds maximum spice level.",
            422,
        )
    unsupported_allergens = sorted(set(additional_allergens or []) - DATASET_ALLERGENS)
    if unsupported_allergens:
        raise ServiceError(
            "unsupported_allergen",
            f"Unsupported allergens: {', '.join(unsupported_allergens)}.",
            422,
        )
    if (user_lat is None) != (user_lng is None):
        raise ServiceError("invalid_coordinates", "Both user coordinates are required.", 422)
    if max_eta_minutes is not None and user_lat is None:
        raise ServiceError(
            "coordinates_required",
            "User coordinates are required to filter by maximum ETA.",
            422,
        )

    statement = (
        select(Dish, Restaurant)
        .join(Restaurant, Restaurant.id == Dish.restaurant_id)
    )
    statement = apply_catalog_guardrails(
        statement,
        Dish,
        Restaurant,
        DishAllergen,
        profile,
        additional_allergens,
    )
    if city:
        statement = statement.where(func.lower(Restaurant.city) == city.strip().casefold())
    if cuisine:
        statement = statement.where(
            func.lower(Restaurant.cuisine) == cuisine.strip().casefold()
        )
    if restaurant_id:
        statement = statement.where(Restaurant.id == restaurant_id)
    if veg is True:
        statement = statement.where(Dish.veg_type == "veg")
    elif veg is False:
        statement = statement.where(Dish.veg_type.in_(("egg", "nonveg")))
    if min_price is not None:
        statement = statement.where(Dish.price >= min_price)
    if max_price is not None:
        statement = statement.where(Dish.price <= max_price)
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)
    if min_spice_level is not None:
        statement = statement.where(Dish.spice_level >= min_spice_level)
    if max_spice_level is not None:
        statement = statement.where(Dish.spice_level <= max_spice_level)
    if max_eta_minutes is not None and user_lat is not None and user_lng is not None:
        eta_expression = eta_minutes_expression(Restaurant, Dish, user_lat, user_lng)
        statement = statement.where(eta_expression <= max_eta_minutes)

    rows = db.execute(
        statement.order_by(Restaurant.rating.desc(), Dish.rating.desc(), Dish.price)
    ).all()
    if query and query.strip():
        scored_rows = []
        for dish, restaurant in rows:
            score = _query_match_score(query, dish.name, restaurant.name)
            if score > 0.0:
                scored_rows.append((score, dish, restaurant))
        scored_rows.sort(
            key=lambda item: (-item[0], -item[2].rating, -item[1].rating, item[1].price)
        )
        rows = [(dish, restaurant) for _, dish, restaurant in scored_rows]
    results = []
    for dish, restaurant in rows:
        eta = (
            eta_minutes(restaurant, dish, user_lat, user_lng)
            if user_lat is not None and user_lng is not None
            else None
        )
        results.append(
            {
                "dish": _dish_data(dish),
                "restaurant": _restaurant_data(restaurant),
                "eta_minutes": eta,
            }
        )
    return results


def get_menu(
    db: Session,
    restaurant_id: str,
    profile: object,
) -> dict[str, Any]:
    restaurant = db.get(Restaurant, restaurant_id)
    if restaurant is None:
        raise ServiceError("restaurant_not_found", "Restaurant not found.", 404)

    dishes = db.scalars(
        select(Dish).where(Dish.restaurant_id == restaurant_id).order_by(Dish.name)
    ).all()
    menu = []
    for dish in dishes:
        reasons = [
            violation
            for violation in (
                restaurant_open_check(restaurant),
                diet_check(dish, profile),
                allergen_check(dish, profile),
            )
            if violation is not None
        ]
        menu.append(
            {
                "dish": _dish_data(dish),
                "can_order": not reasons,
                "reasons": [
                    {"code": violation.code, "message": violation.message}
                    for violation in reasons
                ],
            }
        )
    return {"restaurant": _restaurant_data(restaurant), "dishes": menu}