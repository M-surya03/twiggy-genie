import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  defaultSidebarOpen,
  persistUiState,
  readUiState,
  UI_STATE_STORAGE_KEY,
} from "./uiState.js";

describe("sidebar UI preference", () => {
  it("uses responsive defaults when no preference has been saved", () => {
    assert.deepEqual(readUiState(null, 375), { sidebarOpen: false });
    assert.deepEqual(readUiState(null, 768), { sidebarOpen: true });
    assert.deepEqual(readUiState(null, 1440), { sidebarOpen: true });
    assert.equal(defaultSidebarOpen(767), false);
    assert.equal(defaultSidebarOpen(1024), true);
  });

  it("persists only the sidebar preference and never a token", () => {
    const saved = new Map();
    const storage = {
      getItem: (key) => saved.get(key) ?? null,
      setItem: (key, value) => saved.set(key, value),
    };

    persistUiState(storage, { sidebarOpen: false });
    assert.deepEqual(JSON.parse(saved.get(UI_STATE_STORAGE_KEY)), {
      sidebarOpen: false,
    });
    assert.deepEqual(readUiState(storage, 1440), { sidebarOpen: false });
  });
});
