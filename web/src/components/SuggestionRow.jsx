import { money, normalizeSuggestion } from "./utils.js";

function SpiceDots({ level }) {
  if (!Number.isInteger(level) || level <= 0) {
    return null;
  }
  const capped = Math.min(5, Math.max(1, level));
  const label = capped <= 2 ? "Mild" : capped === 3 ? "Medium" : "Teekha";
  return (
    <span className="spice-dots" aria-label={`Spice level ${capped} of 5 (${label})`}>
      {[1, 2, 3, 4, 5].map((dot) => (
        <span
          key={dot}
          className={`spice-dot${dot <= capped ? " spice-dot-filled" : ""}`}
          aria-hidden="true"
        />
      ))}
      <span className="spice-label">{label}</span>
    </span>
  );
}

export default function SuggestionRow({ options, onSelect, onOpenDetail, busy, reason }) {
  const normalized = (Array.isArray(options) ? options : [])
    .map(normalizeSuggestion)
    .filter(Boolean)
    .slice(0, 5);

  if (normalized.length === 0) {
    return null;
  }

  return (
    <section className="suggestion-section" aria-label="Dish suggestions">
      {reason && <p className="suggestion-reason">{reason}</p>}
      <div className="suggestion-row" role="list">
        {normalized.map((option, index) => (
          <article
            className="suggestion-tile"
            key={`${option.dish_id}-${option.restaurant_id}`}
            role="listitem"
          >
            <button
              type="button"
              className="suggestion-tile-main"
              onClick={() => onOpenDetail?.(option)}
              aria-label={`View details for ${option.name_untrusted} from ${option.restaurant_name_untrusted}`}
            >
              <span className="suggestion-dish-name">{option.name_untrusted}</span>
              <span className="suggestion-restaurant-name">
                {option.restaurant_name_untrusted || "Restaurant"}
              </span>
              <span className="suggestion-tile-meta tabular">
                <span>{money(option.price)}</span>
                {option.eta_minutes != null && <span>{option.eta_minutes} min</span>}
              </span>
              <SpiceDots level={option.spice_level} />
            </button>
            <button
              type="button"
              className="btn btn-secondary suggestion-add-btn"
              disabled={busy}
              onClick={() => onSelect(option, index)}
            >
              <span>{index + 1}.</span> Choose
            </button>
          </article>
        ))}
      </div>
    </section>
  );
}
