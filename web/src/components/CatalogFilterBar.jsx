import { X } from "lucide-react";
import { activeCatalogFilters } from "./catalogFilters.js";

const PRICE_FILTERS = [200, 300, 500];
const SPICE_FILTERS = [
  { label: "Mild", max: 2 },
  { label: "Medium", max: 3 },
  { label: "Hot", max: 4 },
  { label: "Very hot", max: 5 },
];

function FilterChip({ active, children, onClick, title }) {
  return (
    <button
      type="button"
      className={`catalog-filter-chip${active ? " is-active" : ""}`}
      aria-pressed={active}
      title={title}
      onClick={onClick}
    >
      {children}
    </button>
  );
}

export default function CatalogFilterBar({
  query,
  filters,
  cuisineOptions,
  onQueryChange,
  onSearch,
  onFilterChange,
  onClearAll,
  onRemoveFilter,
}) {
  const activeFilters = activeCatalogFilters(filters, query);

  return (
    <section className="catalog-filter-panel" aria-label="Catalog search filters">
      <form
        className="catalog-search-form"
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          onSearch();
        }}
      >
        <label className="visually-hidden" htmlFor="catalog-search-query">
          Search dishes
        </label>
        <input
          id="catalog-search-query"
          type="search"
          value={query}
          placeholder="Search dishes"
          onChange={(event) => onQueryChange(event.target.value)}
        />
        <button type="submit" className="btn btn-secondary">
          Search
        </button>
      </form>

      <div className="catalog-filter-heading">
        <strong>Filters ({activeFilters.length})</strong>
        {activeFilters.length > 0 && (
          <button type="button" className="btn-link" onClick={onClearAll}>
            Clear all
          </button>
        )}
      </div>

      <div className="catalog-filter-groups">
        <div className="catalog-filter-group" role="group" aria-label="Diet">
          <FilterChip
            active={filters.veg === true}
            onClick={() => onFilterChange("veg", true)}
          >
            Veg
          </FilterChip>
          <FilterChip
            active={filters.veg === false}
            onClick={() => onFilterChange("veg", false)}
          >
            Non-veg
          </FilterChip>
        </div>

        <div className="catalog-filter-group" role="group" aria-label="Maximum price">
          {PRICE_FILTERS.map((price) => (
            <FilterChip
              key={price}
              active={filters.max_price === price}
              onClick={() => onFilterChange("max_price", price)}
            >
              Under ₹{price}
            </FilterChip>
          ))}
        </div>

        <div className="catalog-filter-group" role="group" aria-label="Minimum rating">
          <FilterChip
            active={filters.min_rating === 4}
            onClick={() => onFilterChange("min_rating", 4)}
          >
            Rating 4+
          </FilterChip>
        </div>

        <div className="catalog-filter-group" role="group" aria-label="Delivery time">
          <FilterChip
            active={filters.max_eta_minutes === 30}
            title="Uses your current location only when selected."
            onClick={() => onFilterChange("max_eta_minutes", 30)}
          >
            Within 30 min
          </FilterChip>
        </div>

        <div className="catalog-filter-group" role="group" aria-label="Maximum spice level">
          {SPICE_FILTERS.map((spice) => (
            <FilterChip
              key={spice.max}
              active={filters.max_spice_level === spice.max}
              onClick={() => onFilterChange("max_spice_level", spice.max)}
            >
              {spice.label}
            </FilterChip>
          ))}
        </div>

        {cuisineOptions.length > 0 && (
          <div className="catalog-filter-group" role="group" aria-label="Cuisine">
            {cuisineOptions.map((cuisine) => (
              <FilterChip
                key={cuisine}
                active={filters.cuisine === cuisine}
                onClick={() => onFilterChange("cuisine", cuisine)}
              >
                {cuisine}
              </FilterChip>
            ))}
          </div>
        )}
      </div>

      {activeFilters.length > 0 && (
        <div className="catalog-active-filters" aria-label="Active filters">
          {activeFilters.map((filter) => (
            <button
              type="button"
              key={filter.key}
              className="catalog-active-filter"
              onClick={() => onRemoveFilter(filter.key)}
              aria-label={`Remove ${filter.label} filter`}
            >
              {filter.label} <X size={14} strokeWidth={1.8} aria-hidden="true" />
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
