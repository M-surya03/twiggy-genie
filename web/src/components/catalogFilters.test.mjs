import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  activeCatalogFilters,
  buildCatalogSearchParams,
  catalogCuisineOptions,
  resetCatalogSearch,
  toggleCatalogFilter,
} from "./catalogFilters.js";

describe("catalog search filters", () => {
  it("builds the accepted query parameters for each filter", () => {
    const city = "Chennai";
    const profileBudget = null;
    const filters = {
      veg: true,
      max_price: 200,
      min_rating: 4,
      max_eta_minutes: 30,
      max_spice_level: 3,
      cuisine: "South Indian",
    };
    const params = buildCatalogSearchParams({
      query: "dosa",
      city,
      profileBudget,
      filters,
      coordinates: { lat: 13.08, lng: 80.27 },
    });

    assert.deepEqual(Object.fromEntries(params), {
      query: "dosa",
      city: "Chennai",
      veg: "true",
      max_price: "200",
      min_rating: "4",
      max_eta_minutes: "30",
      user_lat: "13.08",
      user_lng: "80.27",
      max_spice_level: "3",
      cuisine: "South Indian",
    });
  });

  it("keeps the profile budget as a server-side cap and omits unavailable ETA coordinates", () => {
    const params = buildCatalogSearchParams({
      city: "Chennai",
      profileBudget: 180,
      filters: { max_price: 300, max_eta_minutes: 30 },
    });

    assert.equal(params.get("max_price"), "180");
    assert.equal(params.has("max_eta_minutes"), false);
    assert.equal(params.has("user_lat"), false);
    assert.equal(params.has("user_lng"), false);
  });

  it("toggles filters, counts the query, and clears both query and chips", () => {
    const withVeg = toggleCatalogFilter({}, "veg", true);
    assert.equal(withVeg.veg, true);
    assert.equal(toggleCatalogFilter(withVeg, "veg", true).veg, null);
    assert.equal(toggleCatalogFilter(withVeg, "veg", false).veg, false);
    assert.equal(activeCatalogFilters(withVeg, "  dosa ").length, 2);
    assert.equal(
      activeCatalogFilters(
        {
          veg: false,
          max_price: 200,
          min_rating: 4,
          max_eta_minutes: 30,
          max_spice_level: 5,
          cuisine: "South Indian",
        },
        "dosa",
      ).length,
      7,
    );
    assert.deepEqual(resetCatalogSearch(), {
      query: "",
      filters: {
        veg: null,
        max_price: null,
        min_rating: null,
        max_eta_minutes: null,
        max_spice_level: null,
        cuisine: null,
      },
    });
  });

  it("gets cuisine choices from current server search results", () => {
    assert.deepEqual(
      catalogCuisineOptions([
        { restaurant: { cuisine: "South Indian" } },
        { restaurant: { cuisine: "South Indian" } },
        { restaurant: { cuisine: "North Indian" } },
      ]),
      ["North Indian", "South Indian"],
    );
  });
});
