import { ORDER_STAGES, formatEta } from "./utils.js";

export default function TrackingBar({ order, updates, state, onClose }) {
  if (!order) {
    return null;
  }
  const currentStatus = updates?.at(-1)?.status ?? order.status ?? "PLACED";
  const currentIndex = Math.max(
    0,
    ORDER_STAGES.findIndex((stage) => stage.key === currentStatus),
  );
  const etaText =
    currentStatus === "DELIVERED"
      ? "Delivered"
      : currentStatus === "CANCELLED"
        ? "Order cancelled"
        : formatEta(order.eta_minutes);

  return (
    <section className="tracking-strip" aria-label="Order tracking">
      <div className="tracking-strip-header">
        <div>
          <span className="tracking-order-label tabular">Order #{order.id}</span>
          {etaText && <span className="tracking-eta tabular"> · {etaText}</span>}
          {state === "reconnecting" && (
            <span className="tracking-reconnecting"> · Reconnecting</span>
          )}
        </div>
        {onClose && (
          <button type="button" className="btn-link" onClick={onClose}>
            Dismiss
          </button>
        )}
      </div>

      <ol className="tracking-stages">
        {ORDER_STAGES.map((stage, idx) => {
          const isCurrent = idx === currentIndex;
          const isDone = idx < currentIndex;
          return (
            <li
              key={stage.key}
              className={`tracking-stage${isCurrent ? " is-current" : ""}${isDone ? " is-done" : ""}`}
              aria-current={isCurrent ? "step" : undefined}
            >
              <span className="stage-marker" aria-hidden="true" />
              <span className="stage-label">{stage.label}</span>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
