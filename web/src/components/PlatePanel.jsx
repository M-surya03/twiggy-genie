import { Minus, Plus, Trash2 } from "lucide-react";
import { formatEta, itemName, money, plateCount, restaurantName } from "./utils.js";

export default function PlatePanel({
  cart,
  etaMinutes,
  restaurantLabel,
  pending,
  expanded,
  onToggle,
  onReviewOrder,
  onUpdateQuantity,
  onRemoveItem,
}) {
  const count = plateCount(cart);
  const items = Array.isArray(cart?.items) ? cart.items : [];
  if (count === 0) {
    return null;
  }
  const etaText = formatEta(etaMinutes);
  const displayRestaurant = restaurantLabel || restaurantName(items[0]);

  return (
    <aside
      className={`plate-panel${pending ? " is-pending" : ""}`}
      aria-label="Your plate"
    >
      <button
        type="button"
        className="plate-bar-toggle"
        aria-expanded={expanded}
        onClick={onToggle}
      >
        <span className="plate-bar-count tabular">
          {count} {count === 1 ? "item" : "items"}
        </span>
        <span className="plate-bar-total tabular">{money(cart.total)}</span>
        <span className="plate-bar-action">{expanded ? "Hide" : "View plate"}</span>
      </button>

      <div className={`plate-body${expanded ? " plate-body-open" : ""}`}>
        <div className="plate-header">
          <h2 className="plate-title">
            Your plate <span className="tabular plate-count">{count}</span>
          </h2>
          {displayRestaurant && <p className="plate-restaurant">{displayRestaurant}</p>}
        </div>

        <ul className="plate-items">
          {items.map((item, idx) => (
            <li className="plate-item" key={`${item.dish_id}-${idx}`}>
              <div className="plate-item-info">
                <span className="plate-item-name">{itemName(item)}</span>
                <span className="plate-item-meta tabular">
                  Qty {item.quantity} · {money(item.unit_price)}
                </span>
                <div className="plate-item-controls" aria-label={`Edit ${itemName(item)}`}>
                  <button
                    type="button"
                    className="plate-item-control"
                    aria-label={`Decrease ${itemName(item)} quantity`}
                    disabled={pending || item.quantity <= 1}
                    onClick={() => onUpdateQuantity(item, item.quantity - 1)}
                  >
                    <Minus size={14} strokeWidth={2} aria-hidden="true" />
                  </button>
                  <span className="plate-item-quantity tabular">{item.quantity}</span>
                  <button
                    type="button"
                    className="plate-item-control"
                    aria-label={`Increase ${itemName(item)} quantity`}
                    disabled={pending || item.quantity >= 100}
                    onClick={() => onUpdateQuantity(item, item.quantity + 1)}
                  >
                    <Plus size={14} strokeWidth={2} aria-hidden="true" />
                  </button>
                  <button
                    type="button"
                    className="plate-item-remove"
                    disabled={pending}
                    onClick={() => onRemoveItem(item)}
                  >
                    <Trash2 size={14} strokeWidth={1.8} aria-hidden="true" />
                    Remove
                  </button>
                </div>
              </div>
              <span className="plate-item-price tabular">{money(item.line_total)}</span>
            </li>
          ))}
        </ul>

        <div className="plate-summary">
          <div className="plate-summary-row">
            <span>Total</span>
            <strong className="tabular">{money(cart.total)}</strong>
          </div>
          {etaText && (
            <p className="plate-eta tabular">{etaText}</p>
          )}
        </div>

        <button
          type="button"
          className="btn btn-primary plate-review-btn"
          disabled={pending}
          onClick={onReviewOrder}
        >
          {pending ? "Updating…" : "Review order"}
        </button>
      </div>
    </aside>
  );
}
