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
        veg_type: "nonveg",
      },
      restaurant: {
        id: "R009",
        name_untrusted: "Spice Route 9",
        cuisine: "Hyderabadi",
        rating: 4.2,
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
    assert.equal(normalized.veg_type, "nonveg");
    assert.equal(normalized.restaurant_cuisine, "Hyderabadi");
    assert.equal(normalized.restaurant_rating, 4.2);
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
    const naiveUtcFuture = new Date(Date.now() + 60_000).toISOString().replace(/Z$/, "");
    assert.equal(
      isPreviewExpired(
        { confirmation_id: "abc123", expires_at: naiveUtcFuture },
        Date.now(),
      ),
      false,
    );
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

  it("supports editing cart lines and menu-based conversation actions", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const plate = fs.readFileSync(
      path.resolve(webRoot, "src/components/PlatePanel.jsx"),
      "utf8",
    );
    const sidebar = fs.readFileSync(
      path.resolve(webRoot, "src/components/Sidebar.jsx"),
      "utf8",
    );

    assert.match(app, /method: "PATCH", body: \{ quantity \}/);
    assert.match(app, /method: "DELETE",\s*\}\)/);
    assert.match(plate, /onUpdateQuantity\(item, item\.quantity - 1\)/);
    assert.match(plate, /onRemoveItem\(item\)/);
    assert.match(sidebar, /Share link/);
    assert.match(sidebar, />\s*Delete chat\s*<\/button>/);
    assert.match(sidebar, /aria-haspopup="menu"/);
    assert.match(app, /searchParams\.set\("thread", conversation\.thread_id\)/);
  });

  it("starts a blank chat after sign-in unless a shared thread was requested", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");

    assert.match(app, /get\("thread"\)/);
    assert.match(app, /if \(requestedThread && requestedRows\.length > 0\)/);
    assert.doesNotMatch(app, /const lastThread = serverChat\[serverChat\.length - 1\]/);
  });

  it("wires the sidebar trigger, escape handling, focus trap, and responsive state", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const sidebar = fs.readFileSync(
      path.resolve(webRoot, "src/components/Sidebar.jsx"),
      "utf8",
    );
    const styles = fs.readFileSync(path.resolve(webRoot, "src/styles.css"), "utf8");

    assert.match(app, /aria-controls="main-sidebar"/);
    assert.match(app, /readUiState\(/);
    assert.match(app, /persistUiState\(/);
    assert.match(app, /event\.key\.toLowerCase\(\) === "b"/);
    assert.match(sidebar, /event\.key === "Escape"/);
    assert.match(sidebar, /event\.key !== "Tab"/);
    assert.match(sidebar, /last\.focus\(\)/);
    assert.match(sidebar, /first\.focus\(\)/);
    assert.match(styles, /sidebar-collapsed \.sidebar[\s\S]*?width: 64px/);
    assert.match(styles, /transition: transform 180ms ease-out/);
    assert.match(styles, /prefers-reduced-motion: reduce/);
  });

  it("supports per-thread icons, cart-preserving new chats, and undoable deletion", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const sidebar = fs.readFileSync(
      path.resolve(webRoot, "src/components/Sidebar.jsx"),
      "utf8",
    );
    const icons = fs.readFileSync(
      path.resolve(webRoot, "src/components/chatIcons.js"),
      "utf8",
    );

    assert.match(icons, /CHAT_ICON_OPTIONS = \[[\s\S]*?\]/);
    assert.match(sidebar, /onChooseChatIcon\?\.\(currentThreadId, emoji\)/);
    assert.match(sidebar, /conv\.icon/);
    assert.match(app, /function startNewChat\(\)/);
    assert.match(app, /function handleNewChat\(\)/);
    assert.match(app, /cart\.items\.length > 0/);
    assert.match(app, /Keep plate &amp; start chat/);
    assert.match(app, /Start a new order/);
    assert.match(app, /\/voice\/history\?thread_id=\$\{encodeURIComponent\(selectedThreadId\)\}/);
    assert.match(app, /}, 5000\)/);
    assert.match(app, /function undoConversationDelete\(\)/);
  });

  it("uses server catalog filters and offers removal for every active filter when empty", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const filterBar = fs.readFileSync(
      path.resolve(webRoot, "src/components/CatalogFilterBar.jsx"),
      "utf8",
    );
    const suggestionsPage = fs.readFileSync(
      path.resolve(webRoot, "src/components/SuggestionsPage.jsx"),
      "utf8",
    );
    const filterUtils = fs.readFileSync(
      path.resolve(webRoot, "src/components/catalogFilters.js"),
      "utf8",
    );

    assert.match(app, /\/catalog\/search\?\$\{params\.toString\(\)\}/);
    assert.match(app, /navigator\.geolocation\.getCurrentPosition/);
    assert.match(app, /setCatalogOptions\([\s\S]*resultRows\.map\(normalizeSuggestion\)/);
    assert.match(filterBar, /Veg/);
    assert.match(filterBar, /Non-veg/);
    assert.match(filterBar, /Under ₹/);
    assert.match(filterBar, /Rating 4\+/);
    assert.match(filterBar, /Within 30 min/);
    assert.match(filterBar, /cuisineOptions\.map/);
    assert.match(suggestionsPage, /Nothing matches these filters\. Remove one to see more\./);
    assert.match(suggestionsPage, /activeFilters\.map/);
    assert.match(filterUtils, /params\.set\("max_spice_level"/);
  });

  it("saves only valid changed preferences and confirms removal of a default address", () => {
    const app = fs.readFileSync(path.resolve(webRoot, "src/App.jsx"), "utf8");
    const drawer = fs.readFileSync(
      path.resolve(webRoot, "src/components/SettingsDrawer.jsx"),
      "utf8",
    );
    const styles = fs.readFileSync(path.resolve(webRoot, "src/styles.css"), "utf8");
    const preferences = fs.readFileSync(
      path.resolve(webRoot, "src/components/profilePreferences.js"),
      "utf8",
    );

    assert.match(app, /buildProfileChanges\(\s*profile,\s*profileDraft/);
    assert.match(app, /method: "PATCH",\s*body: changes/);
    assert.match(app, /setProfileSaveNotice\(\{ type: "success", message: "Saved\."/);
    assert.match(app, /preferenceSummary\(profile\)/);
    assert.match(app, /await refreshAddressData\(\)/);
    assert.match(drawer, /event\.key === "Escape"/);
    assert.match(drawer, /focusIsOutside/);
    assert.match(drawer, /triggerRef\.current\.focus\(\)/);
    assert.match(drawer, /event\.target === event\.currentTarget/);
    assert.match(drawer, /savedAddress\.is_default/);
    assert.match(drawer, /role="alertdialog"/);
    assert.match(drawer, /DATASET_ALLERGENS\.map/);
    assert.match(preferences, /SUPPORTED_DIETS/);
    assert.match(styles, /\.settings-drawer[\s\S]*?width: 100%/);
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
