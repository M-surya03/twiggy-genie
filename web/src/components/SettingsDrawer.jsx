export default function SettingsDrawer({
  open,
  profileDraft,
  onDraftChange,
  onSave,
  weatherMode,
  onWeatherChange,
  busy,
  onClose,
}) {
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
          <h2 id="settings-drawer-title">Favourite dishes</h2>
          <button
            type="button"
            className="btn-link"
            onClick={onClose}
            aria-label="Close favourite dishes"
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
      </div>
    </div>
  );
}
