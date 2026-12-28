import assert from "node:assert/strict";
import fs from "node:fs";
import { describe, it } from "node:test";

import {
  DATASET_ALLERGENS,
  buildProfileChanges,
} from "./profilePreferences.js";

const current = {
  city: "Chennai",
  diet: "veg",
  allergens: ["dairy"],
  budget: 500,
  address: "Old address",
};

function parseCsvRow(line) {
  const fields = [];
  let value = "";
  let quoted = false;
  for (let index = 0; index < line.length; index += 1) {
    const character = line[index];
    if (character === '"' && quoted && line[index + 1] === '"') {
      value += '"';
      index += 1;
    } else if (character === '"') {
      quoted = !quoted;
    } else if (character === "," && !quoted) {
      fields.push(value);
      value = "";
    } else {
      value += character;
    }
  }
  fields.push(value);
  return fields;
}

describe("profile preference changes", () => {
  it("patches only fields that changed", () => {
    const result = buildProfileChanges(current, {
      city: " Chennai ",
      diet: "nonveg",
      allergens: "dairy, peanut",
      budget: "500",
      address: "Old address",
    });

    assert.deepEqual(result, {
      changes: { diet: "nonveg", allergens: ["dairy", "peanut"] },
      error: null,
    });
  });

  it("rejects invalid budgets, diets, and allergens before producing a patch", () => {
    for (const budget of ["0", "-2", "2.5", "1e2"]) {
      assert.equal(
        buildProfileChanges(current, { ...current, budget }).changes,
        null,
      );
    }
    assert.equal(
      buildProfileChanges(current, { ...current, diet: "pescatarian" }).changes,
      null,
    );
    assert.equal(
      buildProfileChanges(current, {
        ...current,
        allergens: "dairy, unknown",
      }).changes,
      null,
    );
  });

  it("keeps the UI allergen options aligned with the supplied dataset", () => {
    const datasetUrl = new URL("../../../data/dishes.csv", import.meta.url);
    const [header, ...rows] = fs.readFileSync(datasetUrl, "utf8")
      .trim()
      .split(/\r?\n/);
    const allergenIndex = parseCsvRow(header).indexOf("allergens");
    assert.notEqual(allergenIndex, -1);
    const allergens = new Set();
    for (const row of rows) {
      const field = parseCsvRow(row)[allergenIndex] ?? "";
      for (const allergen of field.split(";")) {
        if (allergen) allergens.add(allergen);
      }
    }
    assert.deepEqual(DATASET_ALLERGENS, [...allergens].sort());
  });
});
