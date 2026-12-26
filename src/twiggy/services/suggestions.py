from datetime import datetime
from typing import Any

import httpx2
from sqlalchemy.orm import Session

from twiggy.geo import city_coordinates
from twiggy.services.catalog import search_catalog

_RAIN_CODES = set(range(51, 68)) | {80, 81, 82, 95, 96, 99}

_TIME_KEYWORDS: dict[str, tuple[str, ...]] = {
    "breakfast": ("idli", "dosa", "poha", "paratha", "omelette", "sandwich", "coffee", "tea", "chai", "upma"),
    "lunch": ("thali", "biryani", "meal", "rice", "curry", "paneer", "chicken", "dal", "roti"),
    "snacks": ("samosa", "chaat", "momo", "burger", "fries", "pakora", "roll", "chai", "coffee", "sandwich"),
    "dinner": ("biryani", "curry", "naan", "roti", "kebab", "grill", "tandoori", "pasta", "noodles"),
    "late_night": ("biryani", "pizza", "burger", "roll", "noodles", "dessert", "ice cream", "brownie"),
}

_WEATHER_KEYWORDS: dict[str, tuple[str, ...]] = {
    "rainy": ("pakora", "samosa", "chai", "soup", "momo", "biryani", "masala", "spicy", "tandoori"),
    "hot": ("lassi", "ice cream", "shake", "juice", "salad", "raita", "cold", "falooda", "mojito"),
    "cold": ("soup", "chai", "coffee", "masala", "curry", "biryani", "tandoori", "grill", "hot"),
    "pleasant": ("biryani", "grill", "dosa", "paneer", "pasta", "bowl"),
}


def time_of_day_for_hour(hour: int) -> str:
    if 5 <= hour < 11:
        return "breakfast"
    if 11 <= hour < 16:
        return "lunch"
    if 16 <= hour < 19:
        return "snacks"
    if 19 <= hour < 23:
        return "dinner"
    return "late_night"


def _fetch_open_meteo_weather(lat: float, lng: float) -> tuple[str, float | None, str]:
    try:
        response = httpx2.get(
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lng,
                "current": "temperature_2m,weather_code",
            },
            timeout=2.5,
        )
        response.raise_for_status()
        current = response.json().get("current") or {}
        temp = current.get("temperature_2m")
        code = current.get("weather_code")
        if isinstance(code, int) and code in _RAIN_CODES:
            return "rainy", float(temp) if temp is not None else None, "open-meteo"
        if isinstance(temp, (int, float)):
            if temp >= 32:
                return "hot", float(temp), "open-meteo"
            if temp <= 18:
                return "cold", float(temp), "open-meteo"
            return "pleasant", float(temp), "open-meteo"
    except Exception:
        pass
    return "pleasant", None, "fallback"


def contextual_suggestions(
    db: Session,
    user: object,
    *,
    city: str | None = None,
    weather_override: str | None = None,
    hour: int | None = None,
    limit: int = 5,
) -> dict[str, Any]:
    target_city = city or getattr(user, "city", None) or "Bengaluru"
    lat, lng = city_coordinates(target_city)
    resolved_hour = hour if hour is not None else datetime.now().hour
    period = time_of_day_for_hour(resolved_hour)

    normalized_override = (weather_override or "").strip().casefold()
    if normalized_override in {"rainy", "hot", "cold", "pleasant"}:
        weather = normalized_override
        temp_c = None
        weather_source = "manual"
    else:
        weather, temp_c, weather_source = _fetch_open_meteo_weather(lat, lng)

    budget = getattr(user, "budget", None)
    candidates = search_catalog(
        db,
        user,
        city=target_city,
        max_price=budget if isinstance(budget, int) else None,
        user_lat=lat,
        user_lng=lng,
    )

    time_terms = _TIME_KEYWORDS[period]
    weather_terms = _WEATHER_KEYWORDS[weather]

    def rank_key(item: dict[str, Any]) -> tuple[int, float, float, int]:
        text = f"{item['dish']['name']} {item['restaurant']['cuisine']}".casefold()
        score = 0
        for term in time_terms:
            if term in text:
                score += 2
        for term in weather_terms:
            if term in text:
                score += 2
        if weather == "rainy" and item["dish"]["spice_level"] >= 3:
            score += 1
        return (
            -score,
            -float(item["restaurant"]["rating"]),
            -float(item["dish"]["rating"]),
            int(item["dish"]["price"]),
        )

    ranked = sorted(candidates, key=rank_key)[:limit]
    reason = f"Picked for {period.replace('_', ' ')} in {target_city} ({weather} weather)"
    if temp_c is not None:
        reason += f" · {round(temp_c)}°C"

    return {
        "context": {
            "city": target_city,
            "time_of_day": period,
            "weather": weather,
            "temperature_c": temp_c,
            "weather_source": weather_source,
            "reason": reason,
        },
        "results": ranked,
    }
