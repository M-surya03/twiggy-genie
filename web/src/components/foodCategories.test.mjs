import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  FOOD_CATEGORIES,
  visibleFoodCategories,
} from "./foodCategories.js";

describe("food category photography", () => {
  it("uses unique local photos only for cuisines present in search results", () => {
    const categories = visibleFoodCategories(
      FOOD_CATEGORIES.map((category) => category.cuisine),
    );
    assert.equal(categories.length, 8);
    assert.equal(new Set(categories.map((category) => category.image)).size, 8);
    assert.ok(categories.every((category) => category.image.startsWith("/assets/")));
    assert.deepEqual(visibleFoodCategories(["Unknown"]), []);
  });
});
