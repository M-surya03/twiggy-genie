import { useEffect, useState } from "react";
import { api } from "../lib/api";

export default function Orders() {
  const [orders, setOrders] = useState([]);
  const [selected, setSelected] = useState(null);
  const [error, setError] = useState("");

  const load = async () => {
    setError("");
    try { setOrders(await api("/orders/history")); }
    catch (requestError) { setError(requestError.message); }
  };

  useEffect(() => { load(); }, []);

  useEffect(() => {
    if (!selected || ["DELIVERED", "CANCELLED"].includes(selected.status)) return undefined;
    const timer = window.setInterval(async () => {
      try { setSelected(await api(`/orders/${selected.id}`)); } catch {}
    }, 20_000);
    return () => window.clearInterval(timer);
  }, [selected?.id, selected?.status]);

  const open = async (order) => {
    try { setSelected(await api(`/orders/${order.id}`)); }
    catch (requestError) { setError(requestError.message); }
  };

  const cancel = async () => {
    if (!selected) return;
    try {
      setSelected(await api(`/orders/${selected.id}/cancel`, { method: "POST" }));
      await load();
    } catch (requestError) { setError(requestError.message); }
  };

  return (
    <main className="page orders-page">
      <p className="page__eyebrow">Orders</p><h1>Order history</h1>
      {error && <p role="alert">{error}</p>}
      <div className="order-layout">
        <section>
          {orders.map((order) => (
            <button type="button" className="order-row" key={order.id} onClick={() => open(order)}>
              <span><strong>#{order.id}</strong><small>{order.status}</small></span>
              {order.total != null && <strong>₹{order.total}</strong>}
            </button>
          ))}
          {orders.length === 0 && !error && <p>No orders yet.</p>}
        </section>
        {selected && (
          <section className="order-detail">
            <p className="page__eyebrow">Order #{selected.id}</p>
            <h2>{selected.status}</h2>
            {selected.total != null && <strong>₹{selected.total}</strong>}
            {selected.eta_minutes != null && <p>{selected.eta_minutes} min ETA</p>}
            {(selected.details?.delivery_address || selected.details?.delivery_address_snapshot) && (
              <p>{selected.details.delivery_address || selected.details.delivery_address_snapshot}</p>
            )}
            {Array.isArray(selected.details?.items) && (
              <div className="order-items">
                <h3>Items</h3>
                {selected.details.items.map((item, index) => (
                  <div className="order-item" key={item.dish_id || index}>
                    <span>{item.name || item.dish_name || item.dish_id} × {item.quantity}</span>
                    {item.line_total != null && <strong>₹{item.line_total}</strong>}
                  </div>
                ))}
              </div>
            )}
            {Array.isArray(selected.events) && selected.events.length > 0 && (
              <div className="order-events"><h3>Status history</h3>{selected.events.map((event,index)=><p key={`${event.status}-${index}`}>{event.status}{event.created_at ? ` · ${new Date(event.created_at).toLocaleString()}` : ""}</p>)}</div>
            )}
            {["PLACED", "ACCEPTED"].includes(selected.status) && <button type="button" onClick={cancel}>Cancel order</button>}
          </section>
        )}
      </div>
    </main>
  );
}
