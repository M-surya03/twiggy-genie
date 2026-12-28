export const EMPTY_CATALOG_FILTERS = Object.freeze({
  veg: null,
  max_price: null,
  min_rating: null,
  max_eta_minutes: null,
  max_spice_level: null,
  cuisine: null,
});

export function resetCatalogSearch() {
  return { query: "", filters: { ...EMPTY_CATALOG_FILTERS } };
}

export function toggleCatalogFilter(filters, key, value) {
  if (!Object.prototype.hasOwnProperty.call(EMPTY_CATALOG_FILTERS, key)) {
    return filters;
  }
  return {
    ...filters,
    [key]: filters[key] === value ? null : value,
  };
}

export function activeCatalogFilters(filters, query = "") {
  const active = [];
  if (filters.veg === true) active.push({ key: "veg", value: true, label: "Veg" });
  if (filters.veg === false) {
    active.push({ key: "veg", value: false, label: "Non-veg" });
  }
  if (filters.max_price != null) {
    active.push({
      key: "max_price",
      value: filters.max_price,
      label: `Under ₹${filters.max_price}`,
    });
  }
  if (filters.min_rating != null) {
    active.push({ key: "min_rating", value: filters.min_rating, label: "Rating 4+" });
  }
  if (filters.max_eta_minutes != null) {
    active.push({
      key: "max_eta_minutes",
      value: filters.max_eta_minutes,
      label: `Within ${filters.max_eta_minutes} min`,
    });
  }
  if (filters.max_spice_level != null) {
    const spiceLabels = { 2: "Mild", 3: "Medium", 4: "Hot", 5: "Very hot" };
    active.push({
      key: "max_spice_level",
      value: filters.max_spice_level,
      label: `Spice: ${spiceLabels[filters.max_spice_level] ?? filters.max_spice_level}`,
    });
  }
  if (filters.cuisine) {
    active.push({
      key: "cuisine",
      value: filters.cuisine,
      label: `Cuisine: ${filters.cuisine}`,
    });
  }
  if (query.trim()) {
    active.push({ key: "query", value: query.trim(), label: `Search: ${query.trim()}` });
  }
  return active;
}

export function buildCatalogSearchParams({
  query = "",
  city = "",
  profileBudget = null,
  filters = EMPTY_CATALOG_FILTERS,
  coordinates = null,
} = {}) {
  const params = new URLSearchParams();
  const normalizedQuery = query.trim();
  const normalizedCity = city.trim();
  if (normalizedQuery) params.set("query", normalizedQuery);
  if (normalizedCity) params.set("city", normalizedCity);

  if (typeof filters.veg === "boolean") {
    params.set("veg", String(filters.veg));
  }

  const priceLimits = [profileBudget, filters.max_price]
    .map(Number)
    .filter((amount) => Number.isInteger(amount) && amount > 0);
  if (priceLimits.length > 0) {
    params.set("max_price", String(Math.min(...priceLimits)));
  }
  if (filters.min_rating != null) {
    params.set("min_rating", String(filters.min_rating));
  }
  if (
    filters.max_eta_minutes != null &&
    Number.isFinite(coordinates?.lat) &&
    Number.isFinite(coordinates?.lng)
  ) {
    params.set("max_eta_minutes", String(filters.max_eta_minutes));
    params.set("user_lat", String(coordinates.lat));
    params.set("user_lng", String(coordinates.lng));
  }
  if (filters.max_spice_level != null) {
    params.set("max_spice_level", String(filters.max_spice_level));
  }
  if (filters.cuisine) params.set("cuisine", filters.cuisine);

  return params;
}

export function catalogCuisineOptions(rows) {
  const cuisines = new Map();
  for (const row of Array.isArray(rows) ? rows : []) {
    const cuisine = String(row?.restaurant?.cuisine ?? "").trim();
    if (cuisine && !cuisines.has(cuisine.toLowerCase())) {
      cuisines.set(cuisine.toLowerCase(), cuisine);
    }
  }
  return [...cuisines.values()].sort((left, right) =>
    left.localeCompare(right),
  );
}
