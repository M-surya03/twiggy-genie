import { useEffect, useState } from "react";
import { apiRequest } from "../lib/api.ts";
import { friendlyError, money } from "./utils.js";

export default function SharedGroupPage({
  shareCode,
  token,
  activeGroup,
  onCreateGroup,
  onRefreshHostGroup,
  onSyncGroupCart,
  onBack,
  city,
}) {
  const [groupName, setGroupName] = useState("");
  const [sharedGroup, setSharedGroup] = useState(null);
  const [friendName, setFriendName] = useState("");
  const [selectedDishId, setSelectedDishId] = useState("");
  const [quantity, setQuantity] = useState(1);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function loadShared(code, accessToken = token) {
    if (!code) return;
    setBusy(true);
    setError("");
    try {
      const data = await apiRequest(
        `/groups/shared/${encodeURIComponent(code)}`,
        accessToken,
      );
      setSharedGroup(data);
      if (!selectedDishId && data.available_dishes?.length) {
        setSelectedDishId(data.available_dishes[0].dish_id);
      }
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (shareCode) {
      void loadShared(shareCode, token);
    }
  }, [shareCode, token]);

  async function submitFriendItem(event) {
    event.preventDefault();
    if (!friendName.trim() || !selectedDishId) return;
    if (!token) {
      setError("Sign in to add a dish. Your saved diet and allergy profile will be checked.");
      return;
    }
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const updated = await apiRequest(
        `/groups/shared/${encodeURIComponent(shareCode)}/items`,
        token,
        {
          method: "POST",
          body: {
            dish_id: selectedDishId,
            added_by: friendName.trim(),
            quantity: Number(quantity) || 1,
          },
        },
      );
      setSharedGroup(updated);
      setNotice(`Added for ${friendName.trim()}.`);
    } catch (err) {
      setError(friendlyError(err));
    } finally {
      setBusy(false);
    }
  }

  const shareUrl = activeGroup
    ? `${window.location.origin}/group/${encodeURIComponent(activeGroup.share_code)}`
    : "";

  if (shareCode) {
    return (
      <main className="subpage-container">
        <header className="subpage-header">
          <div>
            <h1>{sharedGroup ? sharedGroup.name : "Group order"}</h1>
            {sharedGroup && (
              <p className="muted tabular">
                {sharedGroup.city} · Total {money(sharedGroup.total)}
              </p>
            )}
          </div>
          <button type="button" className="btn btn-secondary" onClick={onBack}>
            {token ? "Open Twiggy" : "Sign in to add"}
          </button>
        </header>

        {error && <p className="inline-notice notice-warning" role="alert">{error}</p>}
        {notice && <p className="inline-notice notice-ok" role="status">{notice}</p>}

        {sharedGroup && (
          <>
            {token ? (
              <>
                <p className="muted">
                  Each addition is checked against your saved diet and allergy profile.
                </p>
                <form className="settings-form" onSubmit={submitFriendItem}>
                  <label htmlFor="grp-friend-name">Your name</label>
                  <input
                    id="grp-friend-name"
                    required
                    maxLength={80}
                    placeholder="Your name"
                    value={friendName}
                    onChange={(e) => setFriendName(e.target.value)}
                  />
                  <label htmlFor="grp-dish">Dish</label>
                  <select
                    id="grp-dish"
                    value={selectedDishId}
                    onChange={(e) => setSelectedDishId(e.target.value)}
                  >
                    {(sharedGroup.available_dishes ?? []).map((dish) => (
                      <option key={dish.dish_id} value={dish.dish_id}>
                        {dish.name} — {dish.restaurant_name} ({money(dish.price)})
                      </option>
                    ))}
                  </select>
                  <label htmlFor="grp-qty">Quantity</label>
                  <input
                    id="grp-qty"
                    type="number"
                    min="1"
                    max="50"
                    value={quantity}
                    onChange={(e) => setQuantity(e.target.value)}
                  />
                  <button type="submit" className="btn btn-primary" disabled={busy}>
                    {busy ? "Adding…" : "Add to group"}
                  </button>
                </form>
              </>
            ) : (
              <p className="inline-notice notice-warning" role="status">
                You can view this shared list. Sign in, then reopen this link to add a dish.
              </p>
            )}

            <h2 className="section-heading">Added items ({sharedGroup.items.length})</h2>
            <ul className="orders-list">
              {sharedGroup.items.map((item) => (
                <li className="order-row" key={item.id}>
                  <div className="order-row-head">
                    <span>{item.dish_name}</span>
                    <strong className="tabular">{money(item.line_total)}</strong>
                  </div>
                  <p className="muted">
                    {item.added_by} · {item.restaurant_name} · Qty {item.quantity}
                  </p>
                </li>
              ))}
            </ul>
          </>
        )}
      </main>
    );
  }

  return (
    <main className="subpage-container">
      <header className="subpage-header">
        <div>
          <h1>Group order</h1>
          <p className="muted">Create a link so friends can add dishes to your plate.</p>
        </div>
        <button type="button" className="btn btn-secondary" onClick={onBack}>
          Back to Genie
        </button>
      </header>

      {token && (
        <form
          className="settings-form"
          onSubmit={(event) => {
            event.preventDefault();
            if (!groupName.trim()) return;
            void onCreateGroup(groupName.trim(), city);
            setGroupName("");
          }}
        >
          <label htmlFor="host-group-name">Group name</label>
          <input
            id="host-group-name"
            required
            maxLength={120}
            placeholder="Friday lunch"
            value={groupName}
            onChange={(e) => setGroupName(e.target.value)}
          />
          <button type="submit" className="btn btn-primary" disabled={!groupName.trim()}>
            Create shared link
          </button>
        </form>
      )}

      {activeGroup && (
        <section className="group-summary">
          <h2>{activeGroup.name}</h2>
          <div className="group-share-row">
            <input type="text" readOnly value={shareUrl} aria-label="Shared group link" />
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => {
                void navigator.clipboard?.writeText(shareUrl);
                setNotice("Link copied.");
              }}
            >
              Copy
            </button>
          </div>
          {notice && <p className="muted">{notice}</p>}
          <ul className="orders-list">
            {(activeGroup.items ?? []).map((item) => (
              <li className="order-row" key={item.id}>
                <div className="order-row-head">
                  <span>{item.dish_name}</span>
                  <strong className="tabular">{money(item.line_total)}</strong>
                </div>
                <p className="muted">{item.added_by} · Qty {item.quantity}</p>
              </li>
            ))}
          </ul>
          <div className="order-row-actions">
            <button type="button" className="btn btn-secondary" onClick={onRefreshHostGroup}>
              Refresh
            </button>
            <button
              type="button"
              className="btn btn-primary"
              disabled={!activeGroup.items?.length}
              onClick={onSyncGroupCart}
            >
              Move to plate ({money(activeGroup.total)})
            </button>
          </div>
        </section>
      )}
    </main>
  );
}
