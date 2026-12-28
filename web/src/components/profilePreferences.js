export const SUPPORTED_DIETS = Object.freeze([
  "veg",
  "nonveg",
  "jain",
  "eggetarian",
]);

export const DATASET_ALLERGENS = Object.freeze([
  "dairy",
  "egg",
  "gluten",
  "peanut",
  "shellfish",
  "soy",
  "tree_nut",
]);

function normalizedAllergens(value) {
  const entries = Array.isArray(value)
    ? value
    : String(value ?? "").split(",");
  const normalized = entries.map((entry) => String(entry).trim().toLowerCase());
  if (normalized.some((entry) => entry && !DATASET_ALLERGENS.includes(entry))) {
    return null;
  }
  return [...new Set(normalized.filter(Boolean))].sort();
}

export function buildProfileChanges(profile, draft) {
  const diet = String(draft.diet ?? "");
  if (!SUPPORTED_DIETS.includes(diet)) {
    return { changes: null, error: "Choose one of the listed diet options." };
  }

  const budgetText = String(draft.budget ?? "").trim();
  const budget = budgetText ? Number(budgetText) : null;
  if (
    budget !== null &&
    (!/^\d+$/.test(budgetText) || !Number.isInteger(budget) || budget <= 0)
  ) {
    return {
      changes: null,
      error: "Budget must be a positive whole number.",
    };
  }

  const allergens = normalizedAllergens(draft.allergens);
  if (allergens === null) {
    return {
      changes: null,
      error: "Choose allergens from the provided list.",
    };
  }
  const currentAllergens = normalizedAllergens(profile.allergens) ?? [];
  const changes = {};
  const city = String(draft.city ?? "").trim() || null;
  const address = String(draft.address ?? "").trim() || null;

  if (city !== (profile.city ?? null)) changes.city = city;
  if (diet !== profile.diet) changes.diet = diet;
  if (JSON.stringify(allergens) !== JSON.stringify(currentAllergens)) {
    changes.allergens = allergens;
  }
  if (budget !== (profile.budget ?? null)) changes.budget = budget;
  if (address !== (profile.address ?? null)) changes.address = address;

  return { changes, error: null };
}
