import { useState } from "react";
import { api } from "../lib/api";
import { useCart } from "../state/cart";
import { useSession } from "../state/session";

export default function Plate({ cart }) {
  const { refreshCart } = useCart() || {};
  const { user } = useSession();
  const [open, setOpen] = useState(false);
  const [lat, setLat] = useState("");
  const [lng, setLng] = useState("");
  const [address, setAddress] = useState(user?.address || "");
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [highValueConfirmed, setHighValueConfirmed] = useState(false);
  const [placed, setPlaced] = useState(null);
  const items = Array.isArray(cart?.items) ? cart.items : [];
  if (!items.length) return null;

  const requestPreview = async (event) => {
    event.preventDefault();
    setError("");
    try {
      setPreview(await api("/orders/preview", {
        method: "POST",
        body: JSON.stringify({ user_lat: Number(lat), user_lng: Number(lng) }),
      }));
    } catch (requestError) {
      setError(requestError.message);
    }
  };

  const placeOrder = async () => {
    if (!preview?.confirmation_id) return;
    if (preview.total > 2000 && !highValueConfirmed) return;
    setError("");
    try {
      setPlaced(await api("/orders/place", {
        method: "POST",
        body: JSON.stringify({
          confirmation_id: preview.confirmation_id,
          confirm_high_value: preview.total > 2000 ? highValueConfirmed : false,
        }),
      }));
    } catch (requestError) {
      setError(requestError.message);
    }
  };

  const changeQuantity = async (dishId, quantity) => {
    if (quantity < 1) return;
    setError("");
    try {
      await api(`/cart/items/${encodeURIComponent(dishId)}`, {
        method: "PATCH",
        body: JSON.stringify({ quantity }),
      });
      await refreshCart?.();
    } catch (requestError) {
      setError(requestError.message);
    }
  };

  const removeItem = async (dishId) => {
    setError("");
    try {
      await api(`/cart/items/${encodeURIComponent(dishId)}`, { method: "DELETE" });
      await refreshCart?.();
    } catch (requestError) {
      setError(requestError.message);
    }
  };

  return (
    <aside className="plate" aria-label="Your order">
      <h2>Your order</h2>
      {items.map((item) => (
        <div className="plate__item" key={item.dish_id}>
          <div><strong>{item.name}</strong><small>Qty {item.quantity}</small></div>
          <div className="plate__item-actions">
            <button type="button" aria-label={`Decrease ${item.name}`} onClick={() => changeQuantity(item.dish_id, item.quantity - 1)}>−</button>
            <span>{item.quantity}</span>
            <button type="button" aria-label={`Increase ${item.name}`} onClick={() => changeQuantity(item.dish_id, item.quantity + 1)}>+</button>
            <button type="button" aria-label={`Remove ${item.name}`} onClick={() => removeItem(item.dish_id)}>×</button>
          </div>
          {item.line_total != null && <span>₹{item.line_total}</span>}
        </div>
      ))}
      {cart.total != null && <div className="plate__total"><span>Total</span><strong>₹{cart.total}</strong></div>}
      <button type="button" className="plate__review" onClick={() => setOpen(true)}>Review order</button>

      {open && (
        <div className="plate__dialog" role="dialog" aria-modal="true" aria-labelledby="review-title">
          <button type="button" className="plate__dialog-close" onClick={() => setOpen(false)} aria-label="Close">×</button>
          {placed ? (
            <>
              <h3 id="review-title">Order placed</h3>
              <p>Order #{placed.id}</p>
              <a href={`/orders/${placed.id}`}>View order</a>
            </>
          ) : (
            <>
              <h3 id="review-title">Review order</h3>
              {!preview ? (
                <form onSubmit={requestPreview} className="plate__coordinates">
                  <label>Delivery address<input value={address} readOnly /></label>
                  <label>Latitude<input type="number" step="any" value={lat} onChange={(event) => setLat(event.target.value)} required /></label>
                  <label>Longitude<input type="number" step="any" value={lng} onChange={(event) => setLng(event.target.value)} required /></label>
                  {error && <p role="alert">{error}</p>}
                  <button type="submit">Create preview</button>
                </form>
              ) : (
                <div>
                  {address && <p>{address}</p>}
                  {Array.isArray(preview.items) && preview.items.map((item, index) => <p key={index}>{item.name || item.dish_name || "Item"} × {item.quantity}</p>)}
                  {preview.total != null && <strong>Total ₹{preview.total}</strong>}
                  {preview.eta_minutes != null && <p>{preview.eta_minutes} min ETA</p>}
                  {preview.total > 2000 && <label><input type="checkbox" checked={highValueConfirmed} onChange={(event) => setHighValueConfirmed(event.target.checked)} /> Confirm high-value order</label>}
                  {error && <p role="alert">{error}</p>}
                  <details><summary>Details</summary><span>Confirmation ID: {preview.confirmation_id}</span></details>
                  <button type="button" disabled={!preview.confirmation_id || (preview.total > 2000 && !highValueConfirmed)} onClick={placeOrder}>Place order</button>
                </div>
              )}
            </>
          )}
        </div>
      )}
      {open && <button type="button" className="plate__dialog-scrim" aria-label="Close" onClick={() => setOpen(false)} />}
    </aside>
  );
}
