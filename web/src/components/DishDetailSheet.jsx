import { X } from "lucide-react";
import { money } from "./utils.js";

export default function DishDetailSheet({ dish, onClose, onFind, busy }) {
  if (!dish) {
    return null;
  }

  return (
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="dish-detail-title"
    >
      <div className="settings-drawer">
        <header className="sheet-header">
          <h2 id="dish-detail-title">{dish.name_untrusted}</h2>
          <button
            type="button"
            className="btn-link"
            onClick={onClose}
            aria-label="Close dish details"
          >
            <X size={18} strokeWidth={1.8} aria-hidden="true" />
          </button>
        </header>

        <div className="dish-detail-body">
          <p className="muted">{dish.restaurant_name_untrusted}</p>
          <p className="dish-detail-price tabular">
            {money(dish.price)}
            {dish.eta_minutes != null ? ` · Arriving in ${dish.eta_minutes} min` : ""}
          </p>
          {dish.veg_type && (
            <p className="dish-detail-tag">
              <span className={dish.veg_type === "veg" ? "text-veg" : "text-nonveg"}>
                {dish.veg_type === "veg" ? "Veg" : dish.veg_type === "egg" ? "Egg" : "Non-veg"}
              </span>
              {Number.isInteger(dish.spice_level) && ` · Spice ${dish.spice_level}/5`}
            </p>
          )}
          {Array.isArray(dish.allergens) && dish.allergens.length > 0 && (
            <p className="dish-detail-allergens">
              Contains: {dish.allergens.join(", ")}
            </p>
          )}
          <button
            type="button"
            className="btn btn-primary"
            disabled={busy}
            onClick={() => {
              onFind(dish);
              onClose();
            }}
          >
            Find this dish
          </button>
        </div>
      </div>
    </div>
  );
}
