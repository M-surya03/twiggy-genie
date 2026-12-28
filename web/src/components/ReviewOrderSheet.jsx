import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { canPlaceOrder, formatEta, isPreviewExpired, itemName, money } from "./utils.js";

export default function ReviewOrderSheet({
  open,
  cart,
  address,
  pendingConfirmation,
  busy,
  notice,
  onClose,
  onRefreshPreview,
  onPlaceOrder,
}) {
  const [reconfirmChecked, setReconfirmChecked] = useState(false);
  const [nowMs, setNowMs] = useState(() => Date.now());
  useEffect(() => {
    setReconfirmChecked(false);
  }, [open, pendingConfirmation?.confirmation_id]);
  useEffect(() => {
    if (!open) return undefined;
    const timer = window.setInterval(() => setNowMs(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [open]);

  if (!open) {
    return null;
  }

  const items = Array.isArray(pendingConfirmation?.items)
    ? pendingConfirmation.items
    : Array.isArray(cart?.items)
      ? cart.items
      : [];
  const total = Number(pendingConfirmation?.total ?? cart?.total ?? 0);
  const etaText = formatEta(pendingConfirmation?.eta_minutes);
  const expired = isPreviewExpired(pendingConfirmation, nowMs);
  const needsReconfirm =
    Boolean(pendingConfirmation?.requires_reconfirmation) || total > 2000;
  const placeEnabled = !busy && canPlaceOrder(pendingConfirmation, reconfirmChecked);

  return (
    <div
      className="sheet-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="review-sheet-title"
    >
      <div className="review-sheet">
        <header className="sheet-header">
          <h2 id="review-sheet-title">Review order</h2>
          <button
            type="button"
            className="btn-link"
            onClick={onClose}
            aria-label="Close order review"
          >
            <X size={18} strokeWidth={1.8} aria-hidden="true" />
          </button>
        </header>

        <ul className="review-items">
          {items.map((item, idx) => (
            <li className="review-item" key={`${item.dish_id}-${idx}`}>
              <span className="review-item-name">
                {item.quantity} × {itemName(item)}
              </span>
              <span className="tabular">{money(item.line_total)}</span>
            </li>
          ))}
        </ul>

        <dl className="review-facts">
          {Number.isFinite(Number(pendingConfirmation?.subtotal)) && (
            <div>
              <dt>Subtotal</dt>
              <dd className="tabular">{money(pendingConfirmation.subtotal)}</dd>
            </div>
          )}
          {Number.isFinite(Number(pendingConfirmation?.delivery_fee)) && (
            <div>
              <dt>Delivery fee</dt>
              <dd className="tabular">{money(pendingConfirmation.delivery_fee)}</dd>
            </div>
          )}
          <div>
            <dt>Total</dt>
            <dd className="tabular">{money(total)}</dd>
          </div>
          {etaText && (
            <div>
              <dt>Estimated arrival</dt>
              <dd className="tabular">{etaText}</dd>
            </div>
          )}
          <div>
            <dt>Delivery address</dt>
            <dd>{address || "Add an address in Settings"}</dd>
          </div>
        </dl>

        {notice && (
          <div className="inline-notice notice-warning" role="alert">
            {notice}
          </div>
        )}

        {expired && (
          <div className="inline-notice notice-warning" role="alert">
            <span>This preview has expired. Review again.</span>
            <button
              type="button"
              className="btn btn-secondary"
              disabled={busy}
              onClick={onRefreshPreview}
            >
              {busy ? "Refreshing…" : "Refresh preview"}
            </button>
          </div>
        )}

        {!expired && needsReconfirm && (
          <label className="reconfirm-check">
            <input
              type="checkbox"
              checked={reconfirmChecked}
              onChange={(event) => setReconfirmChecked(event.target.checked)}
            />
            <span>
              I confirm this order over ₹2,000 ({money(total)}).
            </span>
          </label>
        )}

        <footer className="sheet-actions">
          <button
            type="button"
            className="btn btn-primary"
            disabled={!placeEnabled}
            onClick={onPlaceOrder}
          >
            {busy ? "Placing order…" : "Place order"}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={busy}
            onClick={onClose}
          >
            Edit
          </button>
        </footer>
      </div>
    </div>
  );
}
