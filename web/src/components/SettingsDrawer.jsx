import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import {
  DATASET_ALLERGENS,
  SUPPORTED_DIETS,
} from "./profilePreferences.js";

export default function SettingsDrawer({
  open,
  profileDraft,
  addresses,
  addressNotice,
  saveNotice,
  onDraftChange,
  onSave,
  onAddAddress,
  onSetDefaultAddress,
  onDeleteAddress,
  weatherMode,
  onWeatherChange,
  busy,
  triggerRef,
  onClose,
}) {
  const [addressLabel, setAddressLabel] = useState("");
  const [addressText, setAddressText] = useState("");
  const [addressToRemove, setAddressToRemove] = useState(null);
  const drawerRef = useRef(null);
  const closeButtonRef = useRef(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return undefined;
    const previouslyFocused = document.activeElement;
    requestAnimationFrame(() => closeButtonRef.current?.focus());
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }
      if (event.key !== "Tab") return;
      const focusable = drawerRef.current?.querySelectorAll(
        'a[href], button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable?.length) {
        event.preventDefault();
        return;
      }
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      const focusIsOutside = !drawerRef.current?.contains(document.activeElement);
      if (event.shiftKey && (document.activeElement === first || focusIsOutside)) {
        event.preventDefault();
        last.focus();
      } else if (
        !event.shiftKey &&
        (document.activeElement === last || focusIsOutside)
      ) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      requestAnimationFrame(() => {
        if (triggerRef?.current?.isConnected) {
          triggerRef.current.focus();
        } else if (previouslyFocused?.isConnected) {
          previouslyFocused.focus();
        }
      });
    };
  }, [open]);

  if (!open) {
    return null;
  }

  const selectedAllergens = new Set(
    String(profileDraft.allergens ?? "")
      .split(",")
      .map((allergen) => allergen.trim())
      .filter(Boolean),
  );
  const handleClose = () => {
    setAddressToRemove(null);
    onCloseRef.current();
  };
  const removeAddress = async (savedAddress) => {
    if (savedAddress.is_default) {
      setAddressToRemove(savedAddress);
      return;
    }
    await onDeleteAddress(savedAddress.id);
  };
  const confirmAddressRemoval = async () => {
    const result = await onDeleteAddress(addressToRemove.id);
    if (result !== false) setAddressToRemove(null);
  };

  return (
    <div
      className="drawer-backdrop"
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) handleClose();
      }}
    >
      <div
        className="settings-drawer"
        ref={drawerRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="settings-drawer-title"
        tabIndex={-1}
      >
        <header className="sheet-header">
          <h2 id="settings-drawer-title">Food preferences</h2>
          <button
            type="button"
            className="settings-drawer-close"
            ref={closeButtonRef}
            onClick={handleClose}
            aria-label="Close food preferences"
            title="Close"
          >
            <X size={18} strokeWidth={1.8} aria-hidden="true" />
          </button>
        </header>

        <form className="settings-form" onSubmit={onSave}>
          <label htmlFor="pref-city">City</label>
          <input
            id="pref-city"
            maxLength={80}
            disabled={busy}
            value={profileDraft.city}
            onChange={(e) => onDraftChange({ ...profileDraft, city: e.target.value })}
          />

          <label htmlFor="pref-diet">Diet</label>
          <select
            id="pref-diet"
            disabled={busy}
            value={profileDraft.diet}
            onChange={(e) => onDraftChange({ ...profileDraft, diet: e.target.value })}
          >
            {SUPPORTED_DIETS.map((diet) => (
              <option value={diet} key={diet}>
                {diet === "nonveg"
                  ? "Non-veg"
                  : diet.charAt(0).toUpperCase() + diet.slice(1)}
              </option>
            ))}
          </select>

          <fieldset className="settings-allergen-fieldset">
            <legend>Allergies</legend>
            <div className="settings-allergen-options">
              {DATASET_ALLERGENS.map((allergen) => (
                <label key={allergen}>
                  <input
                    type="checkbox"
                    disabled={busy}
                    checked={selectedAllergens.has(allergen)}
                    onChange={(event) => {
                      const next = new Set(selectedAllergens);
                      if (event.target.checked) next.add(allergen);
                      else next.delete(allergen);
                      onDraftChange({
                        ...profileDraft,
                        allergens: [...next].sort().join(", "),
                      });
                    }}
                  />
                  {allergen.replace(/_/g, " ")}
                </label>
              ))}
            </div>
          </fieldset>

          <label htmlFor="pref-budget">Default budget (₹)</label>
          <input
            id="pref-budget"
            type="number"
            min="1"
            step="1"
            disabled={busy}
            value={profileDraft.budget}
            onChange={(e) => onDraftChange({ ...profileDraft, budget: e.target.value })}
          />

          <label htmlFor="pref-address">Delivery address</label>
          <textarea
            id="pref-address"
            rows={2}
            maxLength={500}
            disabled={busy}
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
          {saveNotice && (
            <p
              className={saveNotice.type === "error" ? "error-message" : "muted"}
              role={saveNotice.type === "error" ? "alert" : "status"}
            >
              {saveNotice.message}
            </p>
          )}
        </form>

        <section className="saved-addresses" aria-labelledby="saved-addresses-title">
          <h3 id="saved-addresses-title">Saved delivery addresses</h3>
          {addressToRemove && (
            <div
              className="address-remove-confirm"
              role="alertdialog"
              aria-labelledby="remove-address-title"
              aria-describedby="remove-address-description"
            >
              <strong id="remove-address-title">Remove default address?</strong>
              <p id="remove-address-description">
                “{addressToRemove.label}” is your default delivery address.
              </p>
              <div>
                <button
                  type="button"
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => setAddressToRemove(null)}
                >
                  Keep address
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={busy}
                  onClick={() => void confirmAddressRemoval()}
                >
                  Remove address
                </button>
              </div>
            </div>
          )}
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
                      onClick={() => void removeAddress(savedAddress)}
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
