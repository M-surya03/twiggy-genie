export const FOOD_CATEGORIES = Object.freeze([
  {
    cuisine: "Biryani",
  },
  {
    cuisine: "South Indian",
  },
  {
    cuisine: "North Indian",
  },
  {
    cuisine: "Chinese",
  },
  {
    cuisine: "Desserts",
  },
  {
    cuisine: "Seafood",
  },
  {
    cuisine: "Healthy",
  },
  {
    cuisine: "Street Food",
  },
]);

export function visibleFoodCategories(cuisineOptions) {
  const available = new Set(
    (Array.isArray(cuisineOptions) ? cuisineOptions : []).map((cuisine) =>
      String(cuisine).toLowerCase(),
    ),
  );
  return FOOD_CATEGORIES.filter((category) =>
    available.has(category.cuisine.toLowerCase()),
  );
}
