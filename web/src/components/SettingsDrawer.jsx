import { useState } from "react";

export default function SettingsDrawer({
  open,
  profileDraft,
  addresses,
  addressNotice,
  onDraftChange,
  onSave,
  onAddAddress,
  onSetDefaultAddress,
  onDeleteAddress,
  weatherMode,
  onWeatherChange,
  busy,
  onClose,
}) {
  const [addressLabel, setAddressLabel] = useState("");
  const [addressText, setAddressText] = useState("");

  if (!open) {
    return null;
  }

  return (
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="settings-drawer-title"
    >
      <div className="settings-drawer">
        <header className="sheet-header">
          <h2 id="settings-drawer-title">Food preferences</h2>
          <button
            type="button"
            className="btn-link"
            onClick={onClose}
            aria-label="Close food preferences"
          >
            Close
          </button>
        </header>

        <form className="settings-form" onSubmit={onSave}>
          <label htmlFor="pref-city">City</label>
          <input
            id="pref-city"
            maxLength={80}
            value={profileDraft.city}
            onChange={(e) => onDraftChange({ ...profileDraft, city: e.target.value })}
          />

          <label htmlFor="pref-diet">Diet</label>
          <select
            id="pref-diet"
            value={profileDraft.diet}
            onChange={(e) => onDraftChange({ ...profileDraft, diet: e.target.value })}
          >
            <option value="veg">Veg</option>
            <option value="nonveg">Non-veg</option>
            <option value="jain">Jain</option>
            <option value="eggetarian">Eggetarian</option>
          </select>

          <label htmlFor="pref-allergens">Allergies</label>
          <input
            id="pref-allergens"
            placeholder="peanut, dairy"
            value={profileDraft.allergens}
            onChange={(e) => onDraftChange({ ...profileDraft, allergens: e.target.value })}
          />

          <label htmlFor="pref-budget">Default budget (₹)</label>
          <input
            id="pref-budget"
            type="number"
            min="1"
            step="1"
            value={profileDraft.budget}
            onChange={(e) => onDraftChange({ ...profileDraft, budget: e.target.value })}
          />

          <label htmlFor="pref-address">Delivery address</label>
          <textarea
            id="pref-address"
            rows={2}
            maxLength={500}
            value={profileDraft.address}
            onChange={(e) => onDraftChange({ ...profileDraft, address: e.target.value })}
          />

          <label htmlFor="pref-weather">Weather suggestions</label>
          <select
            id="pref-weather"
            value={weatherMode}
            onChange={(e) => onWeatherChange(e.target.value)}
          >
            <option value="auto">Auto</option>
            <option value="rainy">Rainy</option>
            <option value="hot">Hot</option>
            <option value="cold">Cold</option>
            <option value="pleasant">Pleasant</option>
          </select>

          <button type="submit" className="btn btn-primary" disabled={busy}>
            {busy ? "Saving…" : "Save preferences"}
          </button>
        </form>

        <section className="saved-addresses" aria-labelledby="saved-addresses-title">
          <h3 id="saved-addresses-title">Saved delivery addresses</h3>
          {addresses?.length ? (
            <ul className="saved-address-list">
              {addresses.map((savedAddress) => (
                <li className="saved-address-row" key={savedAddress.id}>
                  <div>
                    <strong>{savedAddress.label}</strong>
                    {savedAddress.is_default && (
                      <span className="saved-address-default">Default</span>
                    )}
                    <p>{savedAddress.address}</p>
                  </div>
                  <div className="saved-address-actions">
                    {!savedAddress.is_default && (
                      <button
                        type="button"
                        className="btn btn-secondary"
                        disabled={busy}
                        onClick={() => onSetDefaultAddress(savedAddress.id)}
                      >
                        Use as default
                      </button>
                    )}
                    <button
                      type="button"
                      className="btn-link"
                      disabled={busy}
                      onClick={() => onDeleteAddress(savedAddress.id)}
                      aria-label={`Remove ${savedAddress.label} address`}
                    >
                      Remove
                    </button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted">No saved addresses yet.</p>
          )}
          {addressNotice && (
            <p className="muted" role="status">{addressNotice}</p>
          )}
        </section>

        <form
          className="settings-form saved-address-form"
          onSubmit={async (event) => {
            event.preventDefault();
            if (!addressLabel.trim() || !addressText.trim()) return;
            const saved = await onAddAddress({
              label: addressLabel.trim(),
              address: addressText.trim(),
            });
            if (saved) {
              setAddressLabel("");
              setAddressText("");
            }
          }}
        >
          <h3>Add an address</h3>
          <label htmlFor="saved-address-label">Label</label>
          <input
            id="saved-address-label"
            maxLength={80}
            required
            value={addressLabel}
            onChange={(event) => setAddressLabel(event.target.value)}
          />
          <label htmlFor="saved-address-text">Address</label>
          <textarea
            id="saved-address-text"
            rows={2}
            maxLength={500}
            required
            value={addressText}
            onChange={(event) => setAddressText(event.target.value)}
          />
          <button type="submit" className="btn btn-secondary" disabled={busy}>
            Save address
          </button>
        </form>
      </div>
    </div>
  );
}
