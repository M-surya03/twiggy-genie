import json
from functools import lru_cache
from pathlib import Path
from statistics import fmean

_RESTAURANTS_PATH = Path(__file__).resolve().parents[2] / "data" / "restaurants.json"
SUPPORTED_CITIES = (
    "Bengaluru",
    "Mumbai",
    "Delhi",
    "Hyderabad",
    "Chennai",
    "Pune",
)


@lru_cache(maxsize=1)
def _restaurant_locations() -> list[dict[str, object]]:
    with _RESTAURANTS_PATH.open(encoding="utf-8") as data_file:
        data = json.load(data_file)
    if not isinstance(data, list):
        raise ValueError(f"Invalid restaurant dataset: {_RESTAURANTS_PATH}")
    return data


def city_coordinates(city: str) -> tuple[float, float]:
    matching = [
        restaurant
        for restaurant in _restaurant_locations()
        if isinstance(restaurant.get("city"), str)
        and restaurant["city"].casefold() == city.strip().casefold() # type: ignore
    ]
    if not matching:
        raise ValueError(f"No restaurant coordinates available for city {city!r}.")
    latitudes: list[float] = []
    longitudes: list[float] = []
    for restaurant in matching:
        latitude = restaurant.get("lat")
        longitude = restaurant.get("lng")
        if (
            isinstance(latitude, bool)
            or not isinstance(latitude, (int, float))
            or isinstance(longitude, bool)
            or not isinstance(longitude, (int, float))
        ):
            raise ValueError(f"Invalid restaurant coordinates for city {city!r}.")
        latitudes.append(float(latitude))
        longitudes.append(float(longitude))
    return fmean(latitudes), fmean(longitudes)


def known_cities() -> list[str]:
    return sorted(
        {
            city
            for restaurant in _restaurant_locations()
            if isinstance((city := restaurant.get("city")), str)
        }
    )


def known_cuisines() -> list[str]:
    return sorted(
        {
            cuisine
            for restaurant in _restaurant_locations()
            if isinstance((cuisine := restaurant.get("cuisine")), str)
        }
    )