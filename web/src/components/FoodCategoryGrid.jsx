import { ArrowRight } from "lucide-react";
import {
  visibleFoodCategories,
} from "./foodCategories.js";

export default function FoodCategoryGrid({ cuisineOptions, onSelectCuisine }) {
  const categories = visibleFoodCategories(cuisineOptions);
  if (categories.length === 0) return null;

  return (
    <section className="food-category-section" aria-labelledby="food-category-title">
      <div className="food-category-heading">
        <div>
          <p className="suggestion-eyebrow">DISCOVER</p>
          <h2 id="food-category-title">Explore by cuisine</h2>
        </div>
      </div>
      <div className="food-category-grid">
        {categories.map((category) => (
          <button
            type="button"
            className="food-category-card"
            key={category.cuisine}
            onClick={() => onSelectCuisine(category.cuisine)}
            aria-label={`Browse ${category.cuisine}`}
          >
            <span className="food-category-overlay">
              <span>{category.cuisine}</span>
              <ArrowRight size={18} strokeWidth={1.8} aria-hidden="true" />
            </span>
          </button>
        ))}
      </div>
    </section>
  );
}
