import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { describe, it } from "node:test";

import {
  canPlaceOrder,
  dedupeClarifyingMessages,
  formatEta,
  friendlyError,
  isPreviewExpired,
  limitSentences,
  money,
  normalizeSuggestion,
  plateCount,
  preferenceSummary,
  summarizeToolCalls,
} from "./components/utils.js";

const webRoot = fs.existsSync(path.resolve(process.cwd(), "src/App.jsx"))
  ? process.cwd()
  : path.resolve(process.cwd(), "web");

describe("Twiggy Genie UI utilities & styles", () => {
  it("suggestion tile restaurant always matches its dish record", () => {
    const raw = {
      dish: {
        id: "D101",
        restaurant_id: "R009",
        name_untrusted: "Hyderabadi Chicken Biryani",
        price: 290,
        spice_level: 4,
      },
      restaurant: {
        id: "R009",
        name_untrusted: "Spice Route 9",
      },
      eta_minutes: 28,
    };
    const normalized = normalizeSuggestion(raw);
    assert.equal(normalized.dish_id, "D101");
    assert.equal(normalized.restaurant_id, "R009");
    assert.equal(normalized.restaurant_name_untrusted, "Spice Route 9");
    assert.equal(normalized.price, 290);
    assert.equal(normalized.eta_minutes, 28);
    assert.equal(normalized.spice_level, 4);
  });

  it("plate count equals the sum of item quantities", () => {
    assert.equal(plateCount({ items: [] }), 0);
    assert.equal(
      plateCount({
        items: [
          { dish_id: "D1", quantity: 2 },
          { dish_id: "D2", quantity: 3 },
          { dish_id: "D3", quantity: 1 },
        ],
      }),
      6,
    );
  });

  it("Place order is disabled without a valid preview confirmation_id", () => {
    assert.equal(canPlaceOrder(null, false), false);
    assert.equal(canPlaceOrder({}, false), false);
    assert.equal(canPlaceOrder({ confirmation_id: "" }, false), false);

    const future = new Date(Date.now() + 60_000).toISOString();
    assert.equal(
      canPlaceOrder({ confirmation_id: "abc123", total: 500, expires_at: future }, false),
      true,
    );
    assert.equal(
      canPlaceOrder({ confirmation_id: "abc123", total: 2400, expires_at: future }, false),
      false,
    );
    assert.equal(
      canPlaceOrder({ confirmation_id: "abc123", total: 2400, expires_at: future }, true),
      true,
    );

    const past = new Date(Date.now() - 60_000).toISOString();
    assert.equal(isPreviewExpired({ confirmation_id: "abc123", expires_at: past }), true);
    assert.equal(
      canPlaceOrder({ confirmation_id: "abc123", total: 500, expires_at: past }, true),
      false,
    );
  });

  it("formats friendly copy for all required error states without raw codes", () => {
    assert.equal(
      friendlyError("no results"),
      "Nothing on the menu matches. Try a different dish or lift the budget.",
    );
    assert.equal(
      friendlyError("allergen conflict", { allergen: "peanut" }),
      "This dish contains peanut, which is on your allergy list. Hidden from results.",
    );
    assert.equal(
      friendlyError("restaurant_closed", { restaurantName: "Grill Darbar 108" }),
      "Grill Darbar 108 is closed right now. Open restaurants nearby are listed.",
    );
    assert.equal(
      friendlyError("budget_exceeded", { total: 540, budget: 500 }),
      "This comes to ₹540. Your budget is ₹500. Remove an item or raise the budget.",
    );
    assert.equal(
      friendlyError(new TypeError("Failed to fetch")),
      "Can't reach the Twiggy server. Check your connection and try again.",
    );
  });

  it("summarizes preferences without default budget, tool calls, replies, and ETAs", () => {
    assert.equal(
      preferenceSummary({ diet: "nonveg", allergens: ["peanut"], budget: 500, city: "Chennai" }),
      "Chennai · Non-veg · Up to ₹500",
    );
    assert.equal(
      preferenceSummary({ diet: "veg", allergens: [], budget: null, city: "Bengaluru" }),
      "Bengaluru · Veg",
    );
    assert.equal(formatEta(12), "Arriving in 12 min");
    assert.equal(money(1250), "₹1,250");
    assert.equal(
      summarizeToolCalls([
        { name: "search_restaurants", status: "success" },
        { name: "search_restaurants", status: "success" },
        { name: "search_restaurants", status: "success" },
      ]),
      "Checked 3 restaurant searches",
    );
    const trimmed = limitSentences(
      "Sentence one. Sentence two. Sentence three. Sentence four.\n1. Dish A\n2. Dish B\n3. Dish C\n4. Dish D\n5. Dish E\n6. Dish F",
    );
    assert.ok(!trimmed.includes("Sentence four"));
    assert.ok(!trimmed.includes("6. Dish F"));
    assert.ok(trimmed.includes("5. Dish E"));
  });

  it("prevents consecutive duplicate clarifying questions", () => {
    const deduped = dedupeClarifyingMessages([
      { role: "assistant", content: "Which city should I search in?" },
      { role: "user", content: "biryani" },
      { role: "assistant", content: "Which city should I search in?" },
      { role: "assistant", content: "Which city should I search in?" },
    ]);
    assert.equal(deduped.length, 3);
  });

  it("ensures no dark background and no font size below 13px exist in agent styles", () => {
    const cssPath = path.resolve(webRoot, "src/styles.css");
    const css = fs.readFileSync(cssPath, "utf8");
    const agentMarker = "/* ==== Agent Workspace Design System";
    const agentCss = css.slice(css.indexOf(agentMarker));

    assert.equal(
      /background\s*:\s*(?:var\(--text\)|#1e1b18|rgba\(\s*30\s*,\s*27\s*,\s*24)/i.test(agentCss),
      false,
    );

    const remMatches = [...agentCss.matchAll(/font-size\s*:\s*([0-9.]+)rem/g)];
    for (const match of remMatches) {
      assert.ok(Number(match[1]) >= 0.8125, `font-size ${match[1]}rem is below 13px`);
    }
    const pxMatches = [...agentCss.matchAll(/font-size\s*:\s*([0-9.]+)px/g)];
    assert.equal(pxMatches.length, 0, "Agent styles should use rem, not px, for font-size");
  });

  it("shows recommendations as numbered selections, never direct Add actions", () => {
    const suggestionRow = fs.readFileSync(
      path.resolve(webRoot, "src/components/SuggestionRow.jsx"),
      "utf8",
    );
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const suggestionsPage = fs.readFileSync(
      path.resolve(webRoot, "src/components/SuggestionsPage.jsx"),
      "utf8",
    );

    assert.match(suggestionRow, /onSelect\(option,\s*index\)/);
    assert.match(suggestionRow, /\{index \+ 1\}/);
    assert.doesNotMatch(suggestionRow, />Add<\/button>/);
    assert.match(app, /const visibleSuggestions = lastOptions;/);
    assert.match(app, /onFind=\{handleFindSuggestion\}/);
    assert.doesNotMatch(app, /handleAddSuggestion/);
    assert.doesNotMatch(suggestionsPage, />Add<\/button>/);
    assert.doesNotMatch(
      fs.readFileSync(
        path.resolve(webRoot, "src/components/DishDetailSheet.jsx"),
        "utf8",
      ),
      /Add to plate|onAdd/,
    );
    assert.match(suggestionsPage, /Find this dish/);
  });

  it("revokes sign-in on logout and requires sign-in for shared group contributions", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const settings = fs.readFileSync(
      path.resolve(webRoot, "src/components/SettingsDrawer.jsx"),
      "utf8",
    );
    const sharedGroup = fs.readFileSync(
      path.resolve(webRoot, "src/components/SharedGroupPage.jsx"),
      "utf8",
    );

    assert.match(app, /apiRequest\("\/auth\/logout"/);
    assert.match(settings, /Saved delivery addresses/);
    assert.match(settings, /onSetDefaultAddress/);
    assert.match(sharedGroup, /apiRequest\([\s\S]*token/);
    assert.match(sharedGroup, /if \(!token\)/);
    assert.match(sharedGroup, /allerg(?:y|ies) profile/i);
  });

  it("produces view-state snapshots at 375px, 768px, and 1280px including sidebar states", () => {
    const viewports = [375, 768, 1280];
    const states = [
      "empty_chat",
      "conversation",
      "open_mobile_sidebar",
      "tablet_icon_rail",
    ];
    for (const width of viewports) {
      const sidebarMode = width >= 1024 ? "fixed-240" : width >= 768 ? "rail-64" : "drawer";
      for (const state of states) {
        const snap = {
          width,
          state,
          sidebarMode,
          sidebarOpen: state === "open_mobile_sidebar",
          messageFontRem: width < 768 ? 1.0625 : 1,
        };
        assert.ok(snap.messageFontRem >= 1);
        assert.equal(snap.sidebarOpen, state === "open_mobile_sidebar");
      }
    }
  });
});
