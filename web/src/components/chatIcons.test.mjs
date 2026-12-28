import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  CHAT_ICON_OPTIONS,
  CHAT_ICON_LABELS,
  CHAT_ICONS_STORAGE_KEY,
  DEFAULT_CHAT_ICON,
  persistChatIconMap,
  readChatIconMap,
  setThreadChatIcon,
} from "./chatIcons.js";

describe("per-thread chat icons", () => {
  it("provides twelve food icons and a default", () => {
    assert.equal(CHAT_ICON_OPTIONS.length, 12);
    assert.ok(DEFAULT_CHAT_ICON);
    assert.ok(CHAT_ICON_OPTIONS.every((icon) => CHAT_ICON_LABELS[icon]));
  });

  it("updates one thread icon and persists only the non-token icon map", () => {
    const original = { threadA: "soup" };
    const next = setThreadChatIcon(original, "threadB", "pizza");
    const stored = new Map();
    const storage = {
      getItem: (key) => stored.get(key) ?? null,
      setItem: (key, value) => stored.set(key, value),
    };

    assert.deepEqual(original, { threadA: "soup" });
    assert.deepEqual(next, { threadA: "soup", threadB: "pizza" });
    persistChatIconMap(storage, next);
    assert.deepEqual(readChatIconMap(storage), next);
    assert.deepEqual(JSON.parse(stored.get(CHAT_ICONS_STORAGE_KEY)), next);
    assert.equal(Object.keys(JSON.parse(stored.get(CHAT_ICONS_STORAGE_KEY))).includes("token"), false);
  });
});
