export const CHAT_ICONS_STORAGE_KEY = "twiggy-chat-icons";
export const DEFAULT_CHAT_ICON = "utensils";
export const CHAT_ICON_OPTIONS = [
  "utensils",
  "soup",
  "pizza",
  "sandwich",
  "salad",
  "beef",
  "fish",
  "cooking-pot",
  "coffee",
  "cake",
  "ice-cream",
  "cup-soda",
];
export const CHAT_ICON_LABELS = {
  utensils: "Dining",
  soup: "Soup",
  pizza: "Pizza",
  sandwich: "Sandwich",
  salad: "Salad",
  beef: "Grill",
  fish: "Seafood",
  "cooking-pot": "Cooking pot",
  coffee: "Coffee",
  cake: "Dessert",
  "ice-cream": "Ice cream",
  "cup-soda": "Drink",
};

export function readChatIconMap(storage) {
  try {
    const stored = storage?.getItem(CHAT_ICONS_STORAGE_KEY);
    if (!stored) return {};
    const parsed = JSON.parse(stored);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      return {};
    }
    return Object.fromEntries(
      Object.entries(parsed).filter(
        ([threadId, emoji]) =>
          typeof threadId === "string" &&
          CHAT_ICON_OPTIONS.includes(emoji),
      ),
    );
  } catch (error) {
    console.error("[Twiggy chat icon read]", error);
    return {};
  }
}

export function persistChatIconMap(storage, iconMap) {
  try {
    const safeMap = Object.fromEntries(
      Object.entries(iconMap).filter(
        ([threadId, emoji]) =>
          typeof threadId === "string" &&
          CHAT_ICON_OPTIONS.includes(emoji),
      ),
    );
    storage?.setItem(CHAT_ICONS_STORAGE_KEY, JSON.stringify(safeMap));
  } catch (error) {
    console.error("[Twiggy chat icon save]", error);
  }
}

export function setThreadChatIcon(iconMap, threadId, iconId) {
  if (!threadId || !CHAT_ICON_OPTIONS.includes(iconId)) {
    return iconMap;
  }
  return { ...iconMap, [threadId]: iconId };
}
