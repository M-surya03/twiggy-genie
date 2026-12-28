import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  FOOD_CATEGORIES,
  visibleFoodCategories,
} from "./foodCategories.js";

describe("food categories", () => {
  it("lists categories only when present in search results", () => {
    const categories = visibleFoodCategories(
      FOOD_CATEGORIES.map((category) => category.cuisine),
    );
    assert.equal(categories.length, 8);
    assert.ok(categories.every((category) => !("image" in category)));
    assert.deepEqual(visibleFoodCategories(["Unknown"]), []);
  });
});
