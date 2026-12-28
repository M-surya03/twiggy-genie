export const ORDER_STAGES = [
  { key: "PLACED", label: "Placed" },
  { key: "ACCEPTED", label: "Accepted" },
  { key: "PREPARING", label: "Preparing" },
  { key: "OUT_FOR_DELIVERY", label: "Out for delivery" },
  { key: "DELIVERED", label: "Delivered" },
];

export function money(amount) {
  return `₹${Number(amount ?? 0).toLocaleString("en-IN")}`;
}

export function formatEta(minutes) {
  if (!Number.isFinite(Number(minutes)) || Number(minutes) <= 0) {
    return null;
  }
  return `Arriving in ${Math.round(Number(minutes))} min`;
}

export function itemName(item) {
  return (
    item?.name_untrusted ??
    item?.dish_name_untrusted ??
    item?.name ??
    item?.dish_name ??
    "Dish"
  );
}

export function restaurantName(item) {
  return (
    item?.restaurant_name_untrusted ??
    item?.restaurant_name ??
    item?.restaurant?.name_untrusted ??
    item?.restaurant?.name ??
    ""
  );
}

export function plateCount(cart) {
  const items = Array.isArray(cart?.items) ? cart.items : [];
  return items.reduce((sum, item) => sum + Math.max(0, Number(item?.quantity ?? 0)), 0);
}

export function normalizeSuggestion(record) {
  if (!record || typeof record !== "object") {
    return null;
  }
  const dish = record.dish ?? record;
  const restaurant = record.restaurant ?? record;
  const dishId = dish.id ?? record.dish_id;
  const dishName = dish.name_untrusted ?? dish.name ?? record.name_untrusted ?? record.name;
  const restId = restaurant.id ?? dish.restaurant_id ?? record.restaurant_id ?? "";
  const restName =
    restaurant.name_untrusted ??
    restaurant.name ??
    record.restaurant_name_untrusted ??
    record.restaurant_name ??
    "";
  if (!dishId || !dishName) {
    return null;
  }
  return {
    dish_id: dishId,
    name_untrusted: dishName,
    restaurant_id: restId,
    restaurant_name_untrusted: restName,
    restaurant_cuisine:
      restaurant.cuisine ?? record.restaurant_cuisine ?? record.cuisine ?? "",
    restaurant_rating: Number(
      restaurant.rating ?? record.restaurant_rating ?? record.rating ?? 0,
    ),
    price: Number(dish.price ?? record.price ?? 0),
    spice_level: Number.isInteger(dish.spice_level ?? record.spice_level)
      ? Number(dish.spice_level ?? record.spice_level)
      : null,
    eta_minutes:
      Number.isFinite(Number(record.eta_minutes ?? dish.eta_minutes))
        ? Number(record.eta_minutes ?? dish.eta_minutes)
        : null,
    veg_type: dish.veg_type ?? record.veg_type ?? null,
    allergens: Array.isArray(dish.allergens ?? record.allergens)
      ? (dish.allergens ?? record.allergens)
      : [],
  };
}

export function preferenceSummary(profile) {
  if (!profile) {
    return "Set your preferences in Settings";
  }
  const dietLabels = {
    veg: "Veg",
    nonveg: "Non-veg",
    jain: "Jain",
    eggetarian: "Eggetarian",
  };
  const parts = [];
  if (profile.city) {
    parts.push(profile.city);
  }
  if (profile.diet) {
    parts.push(dietLabels[profile.diet] ?? profile.diet);
  }
  if (Number.isFinite(Number(profile.budget)) && Number(profile.budget) > 0) {
    parts.push(`Up to ${money(profile.budget)}`);
  }
  return parts.length > 0 ? parts.join(" · ") : "Add your city and diet in Settings";
}

export function dedupeClarifyingMessages(messages) {
  if (!Array.isArray(messages) || messages.length === 0) {
    return [];
  }
  const result = [];
  let lastAssistantQuestion = null;
  for (const entry of messages) {
    if (entry?.role === "assistant") {
      const normalized = String(entry.content ?? "").trim().toLowerCase();
      const isQuestion = normalized.endsWith("?");
      if (isQuestion && normalized === lastAssistantQuestion) {
        continue;
      }
      lastAssistantQuestion = isQuestion ? normalized : null;
    } else if (entry?.role === "user") {
      lastAssistantQuestion = null;
    }
    result.push(entry);
  }
  return result;
}

export function displayMessage(content) {
  if (typeof content !== "string") {
    return "";
  }
  return content.replace(/<\/?untrusted_restaurant_text>/g, "");
}

export function limitSentences(text, maxSentences = 3) {
  const cleaned = displayMessage(text).trim();
  if (!cleaned) {
    return "";
  }
  const lines = cleaned.split("\n");
  const prose = [];
  const options = [];
  for (const line of lines) {
    const trimmed = line.trim();
    if (/^\d+\.\s+/.test(trimmed)) {
      if (options.length < 5) {
        options.push(trimmed);
      }
    } else if (trimmed) {
      prose.push(trimmed);
    }
  }
  const joinedProse = prose.join(" ");
  const sentences = joinedProse.match(/[^.!?]+[.!?]*/g) ?? [joinedProse];
  const shortProse = sentences.slice(0, maxSentences).join(" ").trim();
  return options.length > 0 ? [shortProse, ...options].filter(Boolean).join("\n") : shortProse;
}

export function summarizeToolCalls(calls) {
  if (!Array.isArray(calls) || calls.length === 0) {
    return "";
  }
  const running = calls.some((c) => c.status === "running");
  if (running) {
    const current = [...calls].reverse().find((c) => c.status === "running");
    if (current?.name === "search_restaurants") return "Checking open restaurants…";
    if (current?.name === "add_to_cart") return "Updating your plate…";
    if (current?.name === "preview_order") return "Preparing your order review…";
    if (current?.name === "place_order") return "Placing your order…";
    return "Working on it…";
  }
  const searchCount = calls.filter((c) => c.name === "search_restaurants").length;
  if (searchCount > 0) {
    return searchCount === 1
      ? "Checked 1 restaurant search"
      : `Checked ${searchCount} restaurant searches`;
  }
  const count = calls.length;
  return count === 1 ? "Completed 1 step" : `Completed ${count} steps`;
}

export function isPreviewExpired(pendingConfirmation, nowMs = Date.now()) {
  if (!pendingConfirmation || !pendingConfirmation.confirmation_id) {
    return true;
  }
  if (!pendingConfirmation.expires_at) {
    return false;
  }
  const rawExpiresAt = String(pendingConfirmation.expires_at).trim();
  const normalizedExpiresAt =
    /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(rawExpiresAt)
      ? `${rawExpiresAt}Z`
      : rawExpiresAt;
  const expiresAt = Date.parse(normalizedExpiresAt);
  if (Number.isNaN(expiresAt)) {
    return false;
  }
  return expiresAt <= nowMs;
}

export function canPlaceOrder(pendingConfirmation, reconfirmChecked, nowMs = Date.now()) {
  if (!pendingConfirmation || typeof pendingConfirmation.confirmation_id !== "string") {
    return false;
  }
  if (!pendingConfirmation.confirmation_id.trim()) {
    return false;
  }
  if (isPreviewExpired(pendingConfirmation, nowMs)) {
    return false;
  }
  const needsReconfirm =
    Boolean(pendingConfirmation.requires_reconfirmation) ||
    Number(pendingConfirmation.total ?? 0) > 2000;
  if (needsReconfirm && !reconfirmChecked) {
    return false;
  }
  return true;
}

export function friendlyError(error, context = {}) {
  const raw =
    error instanceof Error
      ? error.message
      : typeof error === "string"
        ? error
        : error?.message ?? "";
  const code = typeof error?.code === "string" ? error.code : "";
  const lower = `${code} ${raw}`.toLowerCase();

  if (lower.includes("allergen")) {
    const allergen =
      context.allergen ??
      (Array.isArray(context.allergens) && context.allergens[0]) ??
      "an allergen";
    return `This dish contains ${allergen}, which is on your allergy list. Hidden from results.`;
  }
  if (lower.includes("closed")) {
    const rest = context.restaurantName || "This restaurant";
    return `${rest} is closed right now. Open restaurants nearby are listed.`;
  }
  if (lower.includes("budget")) {
    if (context.total && context.budget) {
      return `This comes to ${money(context.total)}. Your budget is ${money(context.budget)}. Remove an item or raise the budget.`;
    }
    return "This order is over your budget. Remove an item or raise the budget.";
  }
  if (lower.includes("does not match") || lower.includes("mismatch")) {
    return "This preview changed. Refresh it before placing the order.";
  }
  if (lower.includes("expired") || lower.includes("confirmation")) {
    return "This preview has expired. Refresh it before placing the order.";
  }
  if (
    lower.includes("can't reach the twiggy server") ||
    lower.includes("network") ||
    lower.includes("fetch") ||
    lower.includes("connection") ||
    lower.includes("stream ended")
  ) {
    return "Can't reach the Twiggy server. Check your connection and try again.";
  }
  if (lower.includes("one_restaurant_per_cart")) {
    return "Your plate already has dishes from another restaurant. Finish that order or clear it first.";
  }
  if (lower.includes("no results") || lower.includes("couldn't find") || lower.includes("not found")) {
    return "Nothing on the menu matches. Try a different dish or lift the budget.";
  }
  if (raw) {
    // Log technical details to console only, never surface raw codes to users
    console.error("[Twiggy error]", code, raw);
  }
  return "Connection lost. Your cart is saved.";
}
