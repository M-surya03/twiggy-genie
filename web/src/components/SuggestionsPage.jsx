import { RefreshCw, SlidersHorizontal } from "lucide-react";
import { formatEta, money } from "./utils.js";
import CatalogFilterBar from "./CatalogFilterBar.jsx";
import {
  activeCatalogFilters,
  EMPTY_CATALOG_FILTERS,
} from "./catalogFilters.js";
import FoodCategoryGrid from "./FoodCategoryGrid.jsx";

const DIET_LABELS = {
  veg: "Vegetarian",
  nonveg: "Non-vegetarian",
  jain: "Jain",
  eggetarian: "Eggetarian",
};

const DISH_TYPE_LABELS = {
  veg: "Veg",
  egg: "Contains egg",
  nonveg: "Non-veg",
};

function Preference({ label, value }) {
  return (
    <div className="suggestion-preference">
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function DishCard({
  dish,
  city,
  diet,
  allergens,
  budget,
  busy,
  onSelect,
  onOpenDetail,
}) {
  const budgetSet = Number.isFinite(Number(budget)) && Number(budget) > 0;
  const profileAllergens = Array.isArray(allergens) ? allergens : [];
  const otherAllergens = dish.allergens.filter(
    (allergen) =>
      !profileAllergens.some(
        (profileAllergen) =>
          String(profileAllergen).toLowerCase() === String(allergen).toLowerCase(),
      ),
  );
  const eta = formatEta(dish.eta_minutes);

  return (
    <article className="suggestion-page-card">
      <div className="suggestion-page-card-content">
        <button
          type="button"
          className="suggestion-page-dish-name"
          onClick={() => onOpenDetail(dish)}
        >
          {dish.name_untrusted}
        </button>
        <p className="suggestion-restaurant-name">
          {dish.restaurant_name_untrusted || "Restaurant"}
        </p>
        <div className="suggestion-page-price-line tabular">
          <strong>{money(dish.price)}</strong>
          {eta && <span>{eta}</span>}
        </div>
        <ul className="suggestion-rule-list" aria-label="Suggestion details">
          {dish.veg_type && (
            <li>{DISH_TYPE_LABELS[dish.veg_type] ?? dish.veg_type}</li>
          )}
          {dish.restaurant_cuisine && <li>{dish.restaurant_cuisine}</li>}
          {dish.restaurant_rating > 0 && (
            <li>Rating {dish.restaurant_rating.toFixed(1)}</li>
          )}
          {city && <li>{city}</li>}
          {diet && <li>Fits your {diet} profile</li>}
          {profileAllergens.length > 0 && (
            <li>Matches your listed allergen filters</li>
          )}
          {budgetSet && dish.price <= Number(budget) && <li>Within budget</li>}
        </ul>
        {otherAllergens.length > 0 && (
          <p className="suggestion-listed-allergens">
            Listed allergens: {otherAllergens.join(", ")}
          </p>
        )}
      </div>
      <button
        type="button"
        className="btn btn-primary suggestion-page-add"
        disabled={busy}
        onClick={() => onSelect(dish)}
      >
        Find this dish
      </button>
    </article>
  );
}

export default function SuggestionsPage({
  profile,
  context,
  options,
  loading,
  error,
  query = "",
  filters = EMPTY_CATALOG_FILTERS,
  cuisineOptions = [],
  busy,
  onQueryChange,
  onFilterChange,
  onClearFilters,
  onRemoveFilter,
  onSearch,
  onSelectCuisine,
  onRefresh,
  onEditPreferences,
  editPreferencesRef,
  onSelect,
  onOpenDetail,
}) {
  const city = context?.city || profile.city || "";
  const diet = DIET_LABELS[profile.diet] ?? "Not set";
  const allergens = Array.isArray(profile.allergens) ? profile.allergens : [];
  const budget = Number(profile.budget);
  const budgetLabel =
    Number.isFinite(budget) && budget > 0 ? `Up to ${money(budget)}` : "No limit set";
  const activeFilters = activeCatalogFilters(filters, query);

  return (
    <section className="chat-column suggestions-page" aria-labelledby="suggestions-title">
      <header className="suggestions-page-header">
        <div>
          <p className="suggestion-eyebrow">PERSONALIZED FOR YOU</p>
          <h1 id="suggestions-title">Dish suggestions</h1>
          <p className="muted">
            Picks are filtered by your city, diet, allergies, and budget.
          </p>
        </div>
        <div className="suggestions-page-actions">
          <button
            type="button"
            className="btn btn-secondary"
            ref={editPreferencesRef}
            onClick={onEditPreferences}
          >
            <SlidersHorizontal size={16} strokeWidth={1.8} aria-hidden="true" />
            Edit preferences
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={loading || busy}
            onClick={onRefresh}
          >
            <RefreshCw size={16} strokeWidth={1.8} aria-hidden="true" />
            {loading ? "Updating…" : "Refresh"}
          </button>
        </div>
      </header>

      <dl className="suggestion-preferences" aria-label="Filters used for suggestions">
        <Preference label="City" value={city || "Choose a supported city"} />
        <Preference label="Diet" value={diet} />
        <Preference
          label="Avoiding"
          value={allergens.length > 0 ? allergens.join(", ") : "None listed in profile"}
        />
        <Preference label="Budget" value={budgetLabel} />
      </dl>

      <FoodCategoryGrid
        cuisineOptions={cuisineOptions}
        onSelectCuisine={onSelectCuisine}
      />

      <CatalogFilterBar
        query={query}
        filters={filters}
        cuisineOptions={cuisineOptions}
        onQueryChange={onQueryChange}
        onSearch={onSearch}
        onFilterChange={onFilterChange}
        onClearAll={onClearFilters}
        onRemoveFilter={onRemoveFilter}
      />

      {loading ? (
        <div className="suggestion-page-skeletons" aria-label="Loading dish suggestions">
          {[1, 2, 3].map((item) => (
            <div className="suggestion-page-skeleton" key={item}>
              <span />
              <span />
              <span />
            </div>
          ))}
        </div>
      ) : error ? (
        <div className="inline-notice notice-warning" role="alert">
          {error}
        </div>
      ) : options.length === 0 ? (
        <div className="suggestion-page-empty">
          {activeFilters.length > 0 ? (
            <>
              <h2>Nothing matches these filters. Remove one to see more.</h2>
              <div className="catalog-empty-filter-actions">
                {activeFilters.map((filter) => (
                  <button
                    type="button"
                    className="catalog-active-filter"
                    key={filter.key}
                    onClick={() => onRemoveFilter(filter.key)}
                  >
                    Remove {filter.label}
                  </button>
                ))}
              </div>
            </>
          ) : (
            <>
              <h2>No matching dishes yet</h2>
              <p>Try a different search or update your food preferences.</p>
              <button
                type="button"
                className="btn btn-secondary"
                onClick={onEditPreferences}
              >
                Edit food preferences
              </button>
            </>
          )}
        </div>
      ) : (
        <div className="suggestion-page-list" aria-label="Suggested dishes">
          {options.map((dish) => (
            <DishCard
              key={`${dish.dish_id}-${dish.restaurant_id}`}
              dish={dish}
              city={city}
              diet={diet !== "Not set" ? diet : ""}
              allergens={allergens}
              budget={profile.budget}
              busy={busy}
              onSelect={onSelect}
              onOpenDetail={onOpenDetail}
            />
          ))}
        </div>
      )}
    </section>
  );
}
