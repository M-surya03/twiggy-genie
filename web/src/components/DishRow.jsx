import { useState } from "react";
import { api } from "../lib/api";
import { useCart } from "../state/cart";

export default function DishRow({ result, onAdded }) {
  const dish = result?.dish || {};
  const restaurant = result?.restaurant || {};
  const eta = result?.eta_minutes;
  const veg = dish.veg_type === "veg";
  const [status, setStatus] = useState("");
  const cartState = useCart();

  const add = async () => {
    if (!dish.id) return;
    setStatus("");
    try {
      const cart = await api("/cart/items", {
        method: "POST",
        body: JSON.stringify({ dish_id: dish.id, quantity: 1, additional_allergens: [] }),
      });
      onAdded?.(cart);
      cartState?.setCart(cart);
      await cartState?.refreshCart();
      setStatus("Added");
    } catch (error) {
      setStatus(error.message);
    }
  };

  return (
    <article className="dish-row">
      <div>
        <strong>{dish.name}</strong>
        <span>{restaurant.name}</span>
      </div>
      {dish.price != null && <strong>₹{dish.price}</strong>}
      {eta != null && <span>{eta} min</span>}
      {dish.veg_type && <span><i className={veg ? "veg-mark" : "nonveg-mark"} />{dish.veg_type}</span>}
      <button type="button" onClick={add} disabled={!dish.id}>{status === "Added" ? "Added" : "Add"}</button>
      {status && status !== "Added" && <span role="alert">{status}</span>}
    </article>
  );
}
