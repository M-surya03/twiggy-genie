import json
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from twiggy.db import SessionLocal
from twiggy.models import Dish, DishAllergen, Restaurant

_DATA_PATH = Path(__file__).resolve().parents[2] / "data"


def seed_catalog(db: Session) -> tuple[int, int]:
    restaurant_rows = json.loads(
        (_DATA_PATH / "restaurants.json").read_text(encoding="utf-8")
    )
    dish_rows = json.loads((_DATA_PATH / "dishes.json").read_text(encoding="utf-8"))

    for row in restaurant_rows:
        db.merge(Restaurant(**row))
    db.flush()

    db.execute(delete(DishAllergen))
    for row in dish_rows:
        dish_data = dict(row)
        allergens = dish_data.get("allergens", [])
        db.merge(Dish(**dish_data))
        db.add_all(
            DishAllergen(dish_id=dish_data["id"], allergen=allergen.casefold())
            for allergen in allergens
        )
    db.commit()
    return len(restaurant_rows), len(dish_rows)


def main() -> None:
    with SessionLocal() as db:
        seed_catalog(db)


if __name__ == "__main__":
    main()