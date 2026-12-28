import { ArrowLeft, MapPin, RefreshCw, RotateCcw } from "lucide-react";
import { money } from "./utils.js";

export default function OrdersPage({ orders, onBack, onTrack, onReorder, onRefresh, busy }) {
  return (
    <main className="subpage-container">
      <header className="subpage-header">
        <div>
          <h1>Your orders</h1>
          <p className="muted">Past and active orders saved to your account.</p>
        </div>
        <div className="subpage-actions">
          <button type="button" className="btn btn-secondary" disabled={busy} onClick={onRefresh}>
            <RefreshCw size={16} strokeWidth={1.8} aria-hidden="true" />
            Refresh
          </button>
          <button type="button" className="btn btn-secondary" onClick={onBack}>
            <ArrowLeft size={16} strokeWidth={1.8} aria-hidden="true" />
            Back to Genie
          </button>
        </div>
      </header>

      {orders.length === 0 ? (
        <p className="empty-copy">No orders yet. Ask Genie for something good to start.</p>
      ) : (
        <ul className="orders-list">
          {orders.map((order) => (
            <li className="order-row" key={order.id}>
              <div className="order-row-head">
                <span className="order-row-title tabular">Order #{order.id}</span>
                <span className="order-row-status">{order.status.replaceAll("_", " ")}</span>
              </div>
              {order.restaurant_name && (
                <p className="muted">{order.restaurant_name}</p>
              )}
              <ul className="order-row-items">
                {(order.items ?? []).map((item) => (
                  <li key={item.id}>
                    <span>{item.quantity} × {item.dish_name}</span>
                    <span className="tabular">{money(item.line_total)}</span>
                  </li>
                ))}
              </ul>
              <div className="order-row-foot">
                <strong className="tabular">{money(order.total)}</strong>
                <div className="order-row-actions">
                  <button type="button" className="btn btn-secondary" onClick={() => onTrack(order)}>
                    <MapPin size={16} strokeWidth={1.8} aria-hidden="true" />
                    Track
                  </button>
                  {order.items?.[0] && (
                    <button
                      type="button"
                      className="btn btn-primary"
                      disabled={busy}
                      onClick={() => onReorder(order.items[0].dish_name)}
                    >
                      <RotateCcw size={16} strokeWidth={1.8} aria-hidden="true" />
                      Reorder
                    </button>
                  )}
                </div>
              </div>
            </li>
          ))}
        </ul>
      )}
    </main>
  );
}
