export const FOOD_CATEGORIES = Object.freeze([
  {
    cuisine: "Biryani",
    image: "/assets/food-categories/biryani.webp",
    alt: "Biryani rice with spiced chicken and fresh herbs",
  },
  {
    cuisine: "South Indian",
    image: "/assets/food-categories/south-indian.webp",
    alt: "South Indian idli, vada, chutneys, and sambar",
  },
  {
    cuisine: "North Indian",
    image: "/assets/food-categories/north-indian.webp",
    alt: "North Indian thali with breads and curries",
  },
  {
    cuisine: "Chinese",
    image: "/assets/food-categories/chinese.webp",
    alt: "Chinese-style stir-fried noodles with vegetables",
  },
  {
    cuisine: "Desserts",
    image: "/assets/food-categories/desserts.webp",
    alt: "Layered chocolate cake with chocolate frosting",
  },
  {
    cuisine: "Seafood",
    image: "/assets/food-categories/seafood.webp",
    alt: "Cooked prawns served with lemon",
  },
  {
    cuisine: "Healthy",
    image: "/assets/food-categories/healthy.webp",
    alt: "Fresh salad bowl with vegetables and avocado",
  },
  {
    cuisine: "Street Food",
    image: "/assets/food-categories/street-food.webp",
    alt: "Golden samosas served with chutney",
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
