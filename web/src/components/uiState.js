export const UI_STATE_STORAGE_KEY = "twiggy-ui-preferences";

export function getUiStorage() {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.localStorage;
  } catch (error) {
    console.error("[Twiggy UI storage access]", error);
    return null;
  }
}

export function defaultSidebarOpen(viewportWidth) {
  return viewportWidth >= 768;
}

export function readUiState(storage, viewportWidth) {
  let sidebarOpen = defaultSidebarOpen(viewportWidth);
  try {
    const stored = storage?.getItem(UI_STATE_STORAGE_KEY);
    if (stored) {
      const parsed = JSON.parse(stored);
      if (
        parsed &&
        typeof parsed === "object" &&
        typeof parsed.sidebarOpen === "boolean"
      ) {
        sidebarOpen = parsed.sidebarOpen;
      }
    }
  } catch (error) {
    console.error("[Twiggy UI state read]", error);
  }
  return { sidebarOpen };
}

export function persistUiState(storage, uiState) {
  try {
    storage?.setItem(
      UI_STATE_STORAGE_KEY,
      JSON.stringify({ sidebarOpen: uiState.sidebarOpen }),
    );
  } catch (error) {
    console.error("[Twiggy UI state save]", error);
  }
}
